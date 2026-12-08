#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib, with optional fitz/pdftotext PDF support)
all-record literature screening, preprint/duplicate clustering, title-bait
detection, study-design classification, conflict escalation, and explainable
priority ranking engine for challenge-2dd1f64c (V2).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shutil
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.I)
DOI_EXTRACT_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
ARXIV_VER_RE = re.compile(r"^(?:arxiv:)?(.+?)(v\d+)$", re.I)
ARXIV_PREFIX_RE = re.compile(r"^arxiv:", re.I)
ARXIV_EXTRACT_RE = re.compile(r"\barxiv[:\s/]*(?:abs/)?([0-9]{4}\.[0-9]{4,5}(?:v\d+)?|[a-z-]+/\d{7}(?:v\d+)?)\b", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff\s]+")
WS_RE = re.compile(r"\s+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

PREPRINT_DOI_PREFIXES = (
    "10.1101/",
    "10.48550/",
    "10.21203/",
    "10.2139/ssrn",
    "10.26434/chemrxiv",
    "10.31219/osf.io",
)
PREPRINT_VENUE_RE = re.compile(r"\b(arxiv|biorxiv|medrxiv|chemrxiv|ssrn|research square|preprint)\b", re.I)
REVIEW_RE = re.compile(
    r"\b(narrative review|systematic review|scoping review|umbrella review|literature review|meta-analysis|meta analysis|critical review|state-of-the-art review|survey)\b|综述|系统评价|meta分析",
    re.I,
)
BENCHMARK_RE = re.compile(
    r"\b(benchmark|dataset|corpus|evaluation suite|leaderboard|shared task|curated database)\b|基准测试|数据集",
    re.I,
)
EMPIRICAL_RE = re.compile(
    r"\b(experiment|measured|observed|trial|cohort|randomized|randomised|prospective|retrospective|ablation|synthesized|synthesised|fabricated|tested|evaluated|patients|cells|catalyst|efficiency|accuracy|yield|p\s*[<≤=])\b|实验|测定|队列|随机对照|临床",
    re.I,
)

STOPWORDS_EN = {
    "the", "and", "for", "with", "from", "that", "this", "into", "onto", "upon", "about",
    "between", "among", "using", "used", "use", "based", "study", "studies", "paper", "papers",
    "literature", "research", "question", "screen", "screened", "screening", "rank", "ranked", "ranking",
    "search", "searched", "searching", "select", "selected", "selecting", "filter", "filtered", "filtering",
    "sort", "sorted", "sorting", "candidate", "candidates",
    "result", "results", "method", "methods", "approach", "analysis", "review", "task", "case",
    "should", "must", "which", "where", "when", "what", "who", "how", "why", "are", "was", "were",
    "been", "being", "have", "has", "had", "not", "but", "can", "could", "will", "would", "may",
    "might", "shall", "all", "any", "each", "both", "more", "most", "other", "some", "such", "than",
    "too", "very", "only", "also", "then", "well", "over", "under", "within", "without", "through",
    "during", "before", "after", "above", "below", "include", "included", "including", "exclude",
    "excluded", "excluding", "relevant", "relevance", "irrelevant", "criteria", "criterion",
    "record", "records", "document", "documents", "evidence", "output", "input", "json", "file",
    "files", "data", "given", "provided", "across", "against", "their", "there", "these", "those",
    "they", "them", "its", "per", "via", "non", "one", "two", "three", "four", "five", "new",
    "high", "low", "effect", "effects", "role", "impact", "evaluate", "evaluating", "determine",
    "identify", "find", "found", "show", "shown", "work", "works", "report", "reported",
}

STOPWORDS_CN = {
    "的", "了", "和", "与", "及", "或", "在", "对", "为", "以", "从", "到", "中", "上", "下",
    "将", "把", "被", "由", "按", "并", "且", "但", "而", "不", "无", "有", "是", "这", "那",
    "该", "其", "等", "进行", "通过", "基于", "围绕", "针对", "研究", "文献", "筛选", "排序",
    "相关性", "结果", "方法", "问题", "候选", "标准", "要求", "案例", "任务", "说明", "证据",
    "判断", "以及", "是否", "需要", "交付", "保留", "排除", "待定", "分析", "评估", "比较",
    "不同", "相关", "主要", "包括", "属于", "方面", "情况", "数据", "论文", "摘要", "标题",
}


def read_text_resilient(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def term_in_text(term: str, text_low: str) -> bool:
    t = term.strip().lower()
    if not t or not text_low:
        return False
    if CJK_RE.search(t):
        return t in text_low
    if len(t) <= 4:
        return re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", text_low) is not None
    return re.search(rf"(?<![a-z0-9]){re.escape(t)}", text_low) is not None


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    s = DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()
    return s.rstrip(".,;)")


def norm_id(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val)).upper().strip()


def parse_arxiv(val: Any) -> str:
    if not val:
        return ""
    s = ARXIV_PREFIX_RE.sub("", str(val).strip())
    m = ARXIV_VER_RE.match(s)
    return (m.group(1) if m else s).lower()


STAGE_MARKER_RE = re.compile(r"[\[(（]\s*(?:preprint|published|revised|draft|预印本|正式版|修订版|草稿)\s*[\])）]", re.I)


def strip_accents(text: str) -> str:
    s = text.replace("ß", "ss").replace("ẞ", "SS").replace("æ", "ae").replace("Æ", "AE").replace("ø", "o").replace("Ø", "O")
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if unicodedata.category(ch) != "Mn")


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = STAGE_MARKER_RE.sub(" ", str(val))
    s = strip_accents(s).lower()
    s = NON_ALNUM_RE.sub(" ", s)
    return WS_RE.sub(" ", s).strip()


def title_jaccard(t1: str, t2: str) -> float:
    s1 = set(norm_title(t1).split())
    s2 = set(norm_title(t2).split())
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def first_author_surname(authors: Any) -> str:
    if not authors:
        return ""
    if isinstance(authors, list) and authors:
        first = authors[0]
        if isinstance(first, dict):
            name = str(first.get("family") or first.get("last") or first.get("name") or "")
        else:
            name = str(first)
    else:
        name = str(authors).split(";")[0].split(" and ")[0]
    name = name.strip()
    if "," in name:
        return norm_title(name.split(",", 1)[0])
    parts = norm_title(name).split()
    return parts[-1] if parts else ""


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, dict) and "date-parts" in val:
        parts = val.get("date-parts", [[]])[0]
        if parts:
            try:
                return int(parts[0])
            except (ValueError, TypeError):
                return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def extract_pdf_text(pdf_path: Path, max_chars: int = 4000) -> str:
    """Extract leading PDF text via PyMuPDF (fitz) with pdftotext fallback."""
    try:
        import fitz  # type: ignore
        chunks: list[str] = []
        with fitz.open(str(pdf_path)) as doc:
            for page in doc[:3]:
                chunks.append(page.get_text("text") or "")
                if sum(len(c) for c in chunks) >= max_chars:
                    break
        text = "\n".join(chunks).strip()
        if text:
            return text[:max_chars]
    except Exception:
        pass

    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return ""
    try:
        proc = subprocess.run(
            [pdftotext, "-l", "3", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()[:max_chars]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


def parse_pdf_metadata_from_text(pdf_path: Path, text: str) -> dict[str, Any]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = pdf_path.stem.replace("_", " ").replace("-", " ")
    for ln in lines[:8]:
        if len(ln) >= 12 and not re.match(r"^(arxiv:|doi:|http|page\s+\d+)", ln, re.I):
            title = ln
            break
    doi_m = DOI_EXTRACT_RE.search(text)
    arxiv_m = ARXIV_EXTRACT_RE.search(text)
    year = parse_year(text[:1200])
    abs_m = re.search(r"(?:^|\n)\s*abstract\b[:.\s]*(.+?)(?:\n\s*(?:1\.?\s*introduction|keywords|index terms)\b|\Z)", text, re.I | re.S)
    abstract = WS_RE.sub(" ", abs_m.group(1)).strip()[:2000] if abs_m else WS_RE.sub(" ", text).strip()[:2000]
    return {
        "record_id": pdf_path.stem,
        "title": title,
        "abstract": abstract,
        "doi": doi_m.group(1) if doi_m else "",
        "arxiv_id": arxiv_m.group(1) if arxiv_m else "",
        "year": year,
    }


def parse_bibtex(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    entry_start = re.compile(r"@([A-Za-z]+)\s*[{(]\s*([^,\s]+)\s*,", re.M)
    matches = list(entry_start.finditer(text))
    for i, m in enumerate(matches):
        etype = m.group(1).lower()
        if etype in ("comment", "preamble", "string"):
            continue
        citekey = m.group(2).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end]
        rec: dict[str, Any] = {"record_id": citekey, "study_type": etype}
        # Parse field = {value} or "value" or bare digits
        pos = 0
        field_re = re.compile(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*")
        while pos < len(body):
            fm = field_re.search(body, pos)
            if not fm:
                break
            fkey = fm.group(1).lower()
            vpos = fm.end()
            while vpos < len(body) and body[vpos].isspace():
                vpos += 1
            if vpos >= len(body):
                break
            if body[vpos] == "{":
                depth = 0
                val_start = vpos + 1
                j = vpos
                while j < len(body):
                    if body[j] == "{":
                        depth += 1
                    elif body[j] == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                fval = body[val_start:j]
                pos = j + 1
            elif body[vpos] == '"':
                j = vpos + 1
                while j < len(body) and not (body[j] == '"' and body[j - 1] != "\\"):
                    j += 1
                fval = body[vpos + 1:j]
                pos = j + 1
            else:
                comma = body.find(",", vpos)
                j = comma if comma != -1 else len(body)
                fval = body[vpos:j].strip().rstrip("})")
                pos = j + 1
            fval = re.sub(r"\\['\"`^~]\s*\{?([A-Za-z])\}?", r"\1", fval)
            fval = WS_RE.sub(" ", fval.replace("{", "").replace("}", "")).strip()
            if fkey == "author":
                rec["authors"] = fval
            elif fkey in ("journal", "booktitle"):
                rec["venue"] = fval
            elif fkey == "eprint":
                rec["arxiv_id"] = fval
            elif fkey in ("note", "keywords", "url"):
                rec[fkey] = fval
                if not rec.get("arxiv_id"):
                    xm = ARXIV_EXTRACT_RE.search(fval)
                    if xm:
                        rec["arxiv_id"] = xm.group(1)
            else:
                rec[fkey] = fval
        records.append(rec)
    return records


def parse_ris(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    authors: list[str] = []
    kw: list[str] = []
    last_tag = ""
    for raw_ln in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$", raw_ln)
        if not m:
            cont = raw_ln.strip()
            if cont and cur:
                if last_tag in ("TI", "T1"):
                    cur["title"] = (cur.get("title", "") + " " + cont).strip()
                elif last_tag in ("AB", "N2"):
                    cur["abstract"] = (cur.get("abstract", "") + " " + cont).strip()
            continue
        tag, val = m.group(1), m.group(2).strip()
        last_tag = tag
        if tag == "TY":
            if cur:
                if authors:
                    cur["authors"] = authors
                if kw:
                    cur["keywords"] = "; ".join(kw)
                records.append(cur)
            cur = {"study_type": val}
            authors, kw = [], []
            last_tag = ""
        elif tag == "ER":
            if cur:
                if authors:
                    cur["authors"] = authors
                if kw:
                    cur["keywords"] = "; ".join(kw)
                records.append(cur)
                cur, authors, kw = {}, [], []
                last_tag = ""
        elif tag in ("TI", "T1"):
            cur["title"] = (cur.get("title", "") + " " + val).strip()
        elif tag in ("AB", "N2"):
            cur["abstract"] = (cur.get("abstract", "") + " " + val).strip()
        elif tag in ("AU", "A1"):
            authors.append(val)
        elif tag in ("PY", "Y1", "DA"):
            if "year" not in cur:
                cur["year"] = val
        elif tag == "DO":
            cur["doi"] = val
        elif tag == "ID":
            cur["record_id"] = val
        elif tag in ("JO", "JF", "T2"):
            cur.setdefault("venue", val)
        elif tag == "M3":
            cur["study_type"] = val
        elif tag == "UR":
            xm = ARXIV_EXTRACT_RE.search(val)
            if xm and not cur.get("arxiv_id"):
                cur["arxiv_id"] = xm.group(1)
        elif tag == "KW":
            kw.append(val)
        elif tag == "AN":
            cur.setdefault("record_id", val)
    if cur:
        if authors:
            cur["authors"] = authors
        if kw:
            cur["keywords"] = "; ".join(kw)
        records.append(cur)
    return records


def _xml_text(el: ET.Element | None) -> str:
    if el is None:
        return ""
    return WS_RE.sub(" ", "".join(el.itertext())).strip()


def parse_xml_records(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return records

    candidates = (
        root.findall(".//PubmedArticle")
        or root.findall(".//article")
        or root.findall(".//record")
        or root.findall(".//result")
        or root.findall(".//entry")
    )
    for idx, node in enumerate(candidates, 1):
        title = _xml_text(
            node.find(".//ArticleTitle")
            or node.find(".//article-title")
            or node.find(".//title")
            or node.find(".//Title")
        )
        abs_parts = [_xml_text(a) for a in (node.findall(".//AbstractText") or node.findall(".//abstract") or node.findall(".//summary"))]
        abstract = " ".join(p for p in abs_parts if p).strip()
        doi = ""
        pmid = ""
        pmcid = ""
        arxiv_id = ""
        for aid in node.findall(".//ArticleId") + node.findall(".//article-id") + node.findall(".//id"):
            id_type = (aid.attrib.get("IdType") or aid.attrib.get("pub-id-type") or "").lower()
            val = _xml_text(aid)
            if id_type == "doi" or (not id_type and val.startswith("10.")):
                doi = doi or val
            elif id_type == "pubmed" or id_type == "pmid":
                pmid = pmid or val
            elif id_type in ("pmc", "pmcid"):
                pmcid = pmcid or val
            elif id_type == "arxiv":
                arxiv_id = arxiv_id or val
        if not doi:
            doi = _xml_text(node.find(".//doi") or node.find(".//DOI"))
        if not pmid:
            pmid = _xml_text(node.find(".//PMID") or node.find(".//pmid"))
        year_el = node.find(".//PubDate/Year") or node.find(".//pub-date/year") or node.find(".//year") or node.find(".//Year")
        year = _xml_text(year_el)
        author_el = node.find(".//Author/LastName") or node.find(".//surname") or node.find(".//author")
        author = _xml_text(author_el)
        venue = _xml_text(node.find(".//Journal/Title") or node.find(".//journal-title") or node.find(".//journal"))
        ptype = "; ".join(_xml_text(pt) for pt in node.findall(".//PublicationType") if _xml_text(pt))
        if title or abstract or doi or pmid:
            records.append({
                "record_id": pmid or pmcid or doi or f"XML-{idx:03d}",
                "title": title,
                "abstract": abstract,
                "doi": doi,
                "pmid": pmid,
                "pmcid": pmcid,
                "arxiv_id": arxiv_id,
                "year": year,
                "authors": author,
                "venue": venue,
                "study_type": ptype,
            })
    return records


def parse_text_or_md_records(path: Path, text: str) -> list[dict[str, Any]]:
    if re.search(r"^\s*TY\s{1,2}-", text, re.M):
        return parse_ris(text)
    if re.search(r"^\s*@[A-Za-z]+\s*[{(]", text, re.M):
        return parse_bibtex(text)

    # Split multi-record blocks if delimited by --- or repeated Title: markers
    blocks = re.split(r"\n\s*---+\s*\n|\n(?=\s*(?:Record\s*ID|Title)\s*:)", text, flags=re.I)
    parsed: list[dict[str, Any]] = []
    if len(blocks) > 1:
        for idx, blk in enumerate(blocks, 1):
            blk = blk.strip()
            if not blk:
                continue
            tm = re.search(r"(?:^|\n)\s*Title\s*:\s*(.+)", blk, re.I)
            am = re.search(r"(?:^|\n)\s*Abstract\s*:\s*(.+?)(?=\n\s*[A-Za-z_ ]+\s*:|\Z)", blk, re.I | re.S)
            dm = DOI_EXTRACT_RE.search(blk)
            xm = ARXIV_EXTRACT_RE.search(blk)
            ym = re.search(r"(?:^|\n)\s*Year\s*:\s*(\d{4})", blk, re.I)
            rm = re.search(r"(?:^|\n)\s*(?:Record[_ ]?ID|ID)\s*:\s*(\S+)", blk, re.I)
            sm = re.search(r"(?:^|\n)\s*Study[_ ]?Type\s*:\s*(.+)", blk, re.I)
            om = re.search(r"(?:^|\n)\s*Opinions?\s*:\s*(.+)", blk, re.I)
            title = tm.group(1).strip() if tm else blk.splitlines()[0].lstrip("#*-0123456789. ").strip()
            if not title and not dm and not am:
                continue
            rec: dict[str, Any] = {
                "record_id": rm.group(1).strip() if rm else f"{path.stem}-{idx:02d}",
                "title": title,
                "abstract": WS_RE.sub(" ", am.group(1)).strip() if am else WS_RE.sub(" ", blk).strip()[:1800],
                "doi": dm.group(1) if dm else "",
                "arxiv_id": xm.group(1) if xm else "",
                "year": ym.group(1) if ym else parse_year(blk),
                "study_type": sm.group(1).strip() if sm else "",
            }
            if om:
                rec["opinions"] = [x.strip() for x in re.split(r"[,;/|]+", om.group(1)) if x.strip()]
            parsed.append(rec)
    if parsed:
        return parsed

    # Single document text/markdown fallback
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    heading = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("#")), "")
    title = heading or lines[0][:140]
    dm = DOI_EXTRACT_RE.search(text)
    xm = ARXIV_EXTRACT_RE.search(text)
    return [{
        "record_id": path.stem,
        "title": title,
        "abstract": WS_RE.sub(" ", text).strip()[:2500],
        "doi": dm.group(1) if dm else "",
        "arxiv_id": xm.group(1) if xm else "",
        "year": parse_year(text[:1000]),
    }]


def detect_publication_stage(raw: dict[str, Any], doi: str, arxiv_id: str, pmid: str, pmcid: str) -> str:
    explicit = str(raw.get("publication_stage") or "").lower().strip()
    if explicit in ("preprint", "published_journal"):
        return explicit
    venue = str(raw.get("venue") or raw.get("journal") or raw.get("container-title") or raw.get("source") or "").lower()
    title_low = str(raw.get("title") or "").lower()
    stype = str(raw.get("study_type") or "").lower()
    if any(doi.startswith(pref) for pref in PREPRINT_DOI_PREFIXES) or PREPRINT_VENUE_RE.search(venue) or "preprint" in stype or re.search(r"[\[(（]\s*(?:preprint|预印本)\s*[\])）]", title_low):
        return "preprint"
    if arxiv_id and not (pmid or pmcid or (doi and not any(doi.startswith(pref) for pref in PREPRINT_DOI_PREFIXES))):
        return "preprint"
    if doi or pmid or pmcid or venue:
        return "published_journal"
    return "unknown"


def classify_study_design(title: str, abstract: str, study_type: str, raw: dict[str, Any]) -> str:
    if (
        raw.get("is_fixture") is True
        or raw.get("fixture") is True
        or "fixture" in study_type
        or "synthetic_fixture" in study_type
        or "synthetic duplicate" in f"{title} {abstract}".lower()
    ):
        return "synthetic_fixture"
    combined = f"{study_type} {title} {abstract[:500]}"
    if REVIEW_RE.search(combined):
        return "review_or_meta"
    if BENCHMARK_RE.search(combined):
        return "benchmark_or_dataset"
    if EMPIRICAL_RE.search(combined) or study_type in ("article", "journal-article", "inproceedings", "research-article", "clinical trial"):
        return "original_empirical"
    return "original_empirical" if abstract else "benchmark_or_dataset" if "data" in title.lower() else "original_empirical"


def normalize_record(raw: dict[str, Any], idx: int, source_loc: str) -> dict[str, Any]:
    rid = str(raw.get("record_id") or raw.get("ref_id") or raw.get("id") or f"REC-{idx:03d}")
    title_raw = raw.get("title") or raw.get("paper_title") or ""
    title = str(title_raw[0]) if isinstance(title_raw, list) and title_raw else str(title_raw or "").strip()
    abstract = str(raw.get("abstract") or raw.get("abstractText") or raw.get("summary") or "").strip()
    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    pmid = norm_id(raw.get("pmid") or raw.get("PMID"))
    pmcid = norm_id(raw.get("pmcid") or raw.get("PMCID"))
    arxiv_id = parse_arxiv(raw.get("arxiv_id") or raw.get("arxiv"))
    year = parse_year(raw.get("year") or raw.get("pub_year") or raw.get("published_year") or raw.get("issued"))
    surname = first_author_surname(raw.get("authors") or raw.get("author") or raw.get("authorString"))
    study_type = str(raw.get("study_type") or raw.get("pub_type") or raw.get("type") or "").lower().strip()
    venue = str(raw.get("venue") or raw.get("journal") or raw.get("container-title") or "").strip()

    opinions: list[str] = []
    for k in ("opinions", "reviewer_opinions", "annotations", "labels"):
        val = raw.get(k)
        if isinstance(val, str) and val.strip():
            for op in re.split(r"[,;/|]+", val):
                if op.strip():
                    opinions.append(op.strip().lower())
        elif isinstance(val, list):
            for x in val:
                if isinstance(x, dict):
                    op = str(x.get("decision") or x.get("label") or x.get("opinion") or "").lower().strip()
                else:
                    op = str(x).lower().strip()
                if op:
                    opinions.append(op)
        elif isinstance(val, dict):
            for _, v in val.items():
                op = str(v).lower().strip()
                if op:
                    opinions.append(op)
    for k in ("opinion", "reviewer_label", "fixture_label"):
        if raw.get(k):
            opinions.append(str(raw[k]).lower().strip())

    if doi:
        ckey = f"doi:{doi}"
    elif pmid:
        ckey = f"pmid:{pmid}"
    elif pmcid:
        ckey = f"pmcid:{pmcid}"
    elif arxiv_id:
        ckey = f"arxiv:{arxiv_id}"
    else:
        ckey = f"tay:{norm_title(title)}|{surname}|{year or 'unk'}"

    pub_stage = detect_publication_stage(raw, doi, arxiv_id, pmid, pmcid)
    design_cls = classify_study_design(title, abstract, study_type, raw)

    return {
        "record_id": rid,
        "canonical_key": ckey,
        "title": title,
        "norm_title": norm_title(title),
        "abstract": abstract,
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "arxiv_id": arxiv_id,
        "year": year,
        "first_author_surname": surname,
        "study_type": study_type,
        "study_design": design_cls,
        "publication_stage": pub_stage,
        "venue": venue,
        "opinions": opinions,
        "source_loc": source_loc,
        "raw": raw,
    }


def same_study(a: dict[str, Any], b: dict[str, Any], thresh: float = 0.88) -> bool:
    if a["doi"] and b["doi"] and a["doi"] == b["doi"]:
        return True
    if a["pmid"] and b["pmid"] and a["pmid"] == b["pmid"]:
        return True
    if a["pmcid"] and b["pmcid"] and a["pmcid"] == b["pmcid"]:
        return True
    if a["arxiv_id"] and b["arxiv_id"] and a["arxiv_id"] == b["arxiv_id"]:
        return True
    if a["norm_title"] and b["norm_title"]:
        if a["norm_title"] == b["norm_title"] and (
            not a["first_author_surname"] or not b["first_author_surname"] or a["first_author_surname"] == b["first_author_surname"]
        ):
            return True
        if title_jaccard(a["title"], b["title"]) >= thresh and a["first_author_surname"] and a["first_author_surname"] == b["first_author_surname"]:
            return True
    return False


def is_conflicting(opinions: list[str]) -> bool:
    pos = any(o in ("include", "keep", "relevant", "accept", "保留", "纳入") for o in opinions)
    neg = any(o in ("exclude", "drop", "irrelevant", "reject", "排除", "不相关") for o in opinions)
    return pos and neg


def extract_keywords_clean(text: str, limit: int = 8) -> list[str]:
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}|[\u4e00-\u9fff]{2,}", text or "")
    out: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        low = tok.lower().strip("-")
        if len(low) < 2 or low in STOPWORDS_EN or low in STOPWORDS_CN:
            continue
        if low.isdigit():
            continue
        if low not in seen:
            seen.add(low)
            out.append(low)
        if len(out) >= limit:
            break
    return out


def extract_criteria(case_data: dict[str, Any], task_md_text: str) -> dict[str, Any]:
    criteria = case_data.get("screening_criteria") or case_data.get("criteria") or {}
    inc_terms = [
        str(x).lower().strip()
        for x in (
            criteria.get("include_terms")
            or criteria.get("required_methods")
            or case_data.get("include_terms")
            or case_data.get("required_methods")
            or case_data.get("keywords")
            or []
        )
        if str(x).strip()
    ]
    title_terms = [
        str(x).lower().strip()
        for x in (criteria.get("title_terms") or criteria.get("target_object") or inc_terms)
        if str(x).strip()
    ]
    exc_types = [
        str(x).lower().strip()
        for x in (criteria.get("exclude_study_types") or case_data.get("exclude_study_types") or [])
        if str(x).strip()
    ]
    year_min = parse_year(criteria.get("year_min") or case_data.get("year_min"))
    year_max = parse_year(criteria.get("year_max") or case_data.get("year_max"))

    tr = criteria.get("time_range") or case_data.get("time_range")
    if isinstance(tr, dict):
        year_min = year_min or parse_year(tr.get("start") or tr.get("min") or tr.get("from"))
        year_max = year_max or parse_year(tr.get("end") or tr.get("max") or tr.get("to"))
    elif isinstance(tr, str):
        yrs = re.findall(r"\b(19\d{2}|20\d{2})\b", tr)
        if len(yrs) >= 2:
            year_min = year_min or int(yrs[0])
            year_max = year_max or int(yrs[1])
        elif len(yrs) == 1:
            year_min = year_min or int(yrs[0])

    if not inc_terms:
        q = " ".join(
            str(case_data.get(k) or "")
            for k in ("research_question", "topic", "query", "target_object", "question")
        ).strip()
        if not q and task_md_text:
            # Extract first substantive non-header line or Question section from task.md
            qm = re.search(r"(?:research question|query|topic|研究问题)\s*[:：]\s*(.+)", task_md_text, re.I)
            q = qm.group(1) if qm else task_md_text[:800]
        inc_terms = extract_keywords_clean(q, limit=6)
        if not title_terms:
            title_terms = list(inc_terms)

    if not exc_types and task_md_text:
        if re.search(r"exclude.*(?:narrative review|editorial|commentary)", task_md_text, re.I):
            exc_types = ["narrative review"]

    return {
        "include_terms": inc_terms,
        "title_terms": title_terms,
        "exclude_study_types": exc_types,
        "year_min": year_min,
        "year_max": year_max,
    }


def select_best_abstract_quote(abstract: str, terms: list[str], max_len: int = 240) -> str:
    if not abstract:
        return ""
    sents = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", abstract) if s.strip()]
    if not sents:
        return abstract[:max_len].strip()
    scored = sorted(
        sents,
        key=lambda s: (-sum(1 for t in terms if term_in_text(t, s.lower())), -len(s)),
    )
    best = scored[0]
    return best[:max_len].strip()


def discover_input_dir(explicit: str, explicit_case_json: Path | None = None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() and p.is_dir() else None
    if explicit_case_json is not None and explicit_case_json.parent.exists():
        return explicit_case_json.parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            if (cand / "case.json").exists() or any(cand.iterdir()):
                return cand
    return None


def discover_case_json(explicit: str, input_dir: Path | None = None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() else None
    cands = []
    if input_dir is not None:
        cands.append(input_dir / "case.json")
    cands.extend([
        Path("/input/case.json"),
        Path("/app/input/case.json"),
        Path("./input/case.json"),
        Path("./case.json"),
    ])
    for cand in cands:
        if cand.exists() and cand.is_file():
            return cand
    return None


def discover_out_dir(explicit: str) -> Path:
    if explicit:
        return Path(explicit)
    return Path("/app/output") if Path("/app").exists() else Path("./output")


CSV_COL_ALIASES = {
    "record_id": "record_id", "record id": "record_id", "id": "record_id", "ref_id": "record_id",
    "accession number": "record_id", "eid": "record_id", "ut": "record_id",
    "title": "title", "article title": "title", "document title": "title", "paper title": "title", "ti": "title",
    "abstract": "abstract", "abstract note": "abstract", "summary": "abstract", "ab": "abstract",
    "authors": "authors", "author": "authors", "author(s)": "authors", "au": "authors",
    "year": "year", "publication year": "year", "pub_year": "year", "published_year": "year", "py": "year",
    "doi": "doi", "di": "doi",
    "pmid": "pmid", "pubmed id": "pmid",
    "pmcid": "pmcid", "pmc id": "pmcid",
    "arxiv_id": "arxiv_id", "arxiv": "arxiv_id", "eprint": "arxiv_id",
    "venue": "venue", "journal": "venue", "source title": "venue", "publication title": "venue",
    "study_type": "study_type", "study type": "study_type", "document type": "study_type", "publication type": "study_type", "type": "study_type",
    "publication_stage": "publication_stage", "publication stage": "publication_stage",
    "opinions": "opinions", "labels": "opinions",
}


def _norm_csv_row(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in row.items():
        if k is None:
            continue
        ck = k.lstrip("\ufeff").strip().lower()
        mapped = CSV_COL_ALIASES.get(ck, ck)
        if mapped not in out or not out[mapped]:
            out[mapped] = v
    return out


def load_records_from_file(p: Path, rel: str, start_idx: int) -> list[dict[str, Any]]:
    suf = p.suffix.lower()
    raw_items: list[tuple[dict[str, Any], str]] = []

    if suf == ".json":
        try:
            pay = json.loads(read_text_resilient(p))
            items: list[dict[str, Any]] = []
            if isinstance(pay, list):
                items = [x for x in pay if isinstance(x, dict)]
            elif isinstance(pay, dict):
                if isinstance(pay.get("message"), dict) and isinstance(pay["message"].get("items"), list):
                    items.extend(x for x in pay["message"]["items"] if isinstance(x, dict))
                if isinstance(pay.get("resultList"), dict) and isinstance(pay["resultList"].get("result"), list):
                    items.extend(x for x in pay["resultList"]["result"] if isinstance(x, dict))
                for k in ("candidates", "records", "items", "results", "papers", "works", "exports", "entries"):
                    if isinstance(pay.get(k), list):
                        items.extend(x for x in pay[k] if isinstance(x, dict))
                if not items and (pay.get("title") or pay.get("doi") or pay.get("DOI")):
                    items.append(pay)
            for idx, item in enumerate(items):
                raw_items.append((item, f"{rel}[{idx}]"))
        except (OSError, json.JSONDecodeError):
            pass
    elif suf in (".jsonl", ".ndjson"):
        try:
            for lno, line in enumerate(read_text_resilient(p).splitlines(), 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        raw_items.append((obj, f"{rel}:line{lno}"))
                except json.JSONDecodeError:
                    continue
        except OSError:
            pass
    elif suf in (".csv", ".tsv"):
        delim = "\t" if suf == ".tsv" else ","
        try:
            txt = read_text_resilient(p)
            for idx, row in enumerate(csv.DictReader(io.StringIO(txt), delimiter=delim), 2):
                raw_items.append((_norm_csv_row(dict(row)), f"{rel}:row{idx}"))
        except OSError:
            pass
    elif suf == ".bib":
        try:
            for idx, item in enumerate(parse_bibtex(read_text_resilient(p)), 1):
                raw_items.append((item, f"{rel}:bib[{idx}]"))
        except OSError:
            pass
    elif suf == ".ris":
        try:
            for idx, item in enumerate(parse_ris(read_text_resilient(p)), 1):
                raw_items.append((item, f"{rel}:ris[{idx}]"))
        except OSError:
            pass
    elif suf == ".xml":
        try:
            for idx, item in enumerate(parse_xml_records(read_text_resilient(p)), 1):
                raw_items.append((item, f"{rel}:xml[{idx}]"))
        except OSError:
            pass
    elif suf in (".txt", ".md"):
        try:
            txt = read_text_resilient(p)
            for idx, item in enumerate(parse_text_or_md_records(p, txt), 1):
                raw_items.append((item, f"{rel}:doc[{idx}]"))
        except OSError:
            pass
    elif suf == ".pdf":
        txt = extract_pdf_text(p)
        meta = parse_pdf_metadata_from_text(p, txt)
        raw_items.append((meta, rel))

    return [normalize_record(item, start_idx + i, loc) for i, (item, loc) in enumerate(raw_items)]


def analyze_directory(
    input_dir: Path | None,
    case_json_path: Path | None = None,
    shallow_only: bool = False,
) -> dict[str, Any]:
    case_path = case_json_path or (input_dir / "case.json" if input_dir else None)
    case_data: dict[str, Any] = {}
    if case_path and case_path.exists():
        try:
            loaded = json.loads(read_text_resilient(case_path))
            if isinstance(loaded, dict):
                case_data = loaded
        except (OSError, json.JSONDecodeError):
            case_data = {}

    case_id = str(case_data.get("case_id") or "UNKNOWN_CASE")
    task_md_path = (input_dir / "task.md") if input_dir else None
    task_md_text = read_text_resilient(task_md_path) if (task_md_path and task_md_path.exists()) else ""

    crit = extract_criteria(case_data, task_md_text)
    inc_terms: list[str] = crit["include_terms"]
    title_terms: list[str] = crit["title_terms"]
    exc_types: list[str] = crit["exclude_study_types"]
    year_min: int | None = crit["year_min"]
    year_max: int | None = crit["year_max"]

    raw_records: list[dict[str, Any]] = []
    for k in ("candidates", "records", "papers", "exports", "results"):
        val = case_data.get(k)
        if isinstance(val, list):
            for idx, item in enumerate(val):
                if isinstance(item, dict):
                    raw_records.append(normalize_record(item, len(raw_records) + 1, f"case.json:{k}[{idx}]"))
    for r_idx, rnd in enumerate(case_data.get("search_rounds", []) or []):
        if isinstance(rnd, dict):
            for h_idx, item in enumerate(rnd.get("results", []) or []):
                if isinstance(item, dict):
                    raw_records.append(
                        normalize_record(item, len(raw_records) + 1, f"case.json:search_rounds[{r_idx}].results[{h_idx}]")
                    )

    if input_dir is not None and input_dir.exists():
        scanner = sorted(input_dir.iterdir()) if shallow_only else sorted(input_dir.rglob("*"))
        for p in scanner:
            if not p.is_file():
                continue
            if case_path and p.resolve() == case_path.resolve():
                continue
            if p.name.lower() in ("case.json", "task.md"):
                continue
            rel = p.relative_to(input_dir).as_posix()
            recs = load_records_from_file(p, rel, len(raw_records) + 1)
            raw_records.extend(recs)

    # Cluster duplicates & preprint-vs-published pairs (with transitive merge)
    clusters: list[dict[str, Any]] = []
    for rec in raw_records:
        hits = [cl for cl in clusters if any(same_study(rec, m) for m in cl["members"])]
        if not hits:
            clusters.append({"members": [rec], "primary": rec, "all_opinions": list(rec["opinions"])})
        else:
            target = hits[0]
            for extra in hits[1:]:
                target["members"].extend(extra["members"])
                target["all_opinions"].extend(extra["all_opinions"])
                clusters.remove(extra)
            target["members"].append(rec)
            target["all_opinions"].extend(rec["opinions"])
            # Prefer published_journal over preprint as primary record
            best = max(
                target["members"],
                key=lambda m: (
                    2 if m["publication_stage"] == "published_journal" else (1 if m["publication_stage"] == "unknown" else 0),
                    1 if m["abstract"] else 0,
                    1 if m["doi"] else 0,
                ),
            )
            for m in target["members"]:
                if not best["abstract"] and m["abstract"]:
                    best["abstract"] = m["abstract"]
                if not best["year"] and m["year"]:
                    best["year"] = m["year"]
            target["primary"] = best

    all_record_audit: list[dict[str, Any]] = []
    duplicate_clusters: list[dict[str, Any]] = []
    duplicates_merged = 0

    for cl in clusters:
        prim = cl["primary"]
        stages = {m["publication_stage"] for m in cl["members"]}
        has_preprint_published = "preprint" in stages and "published_journal" in stages
        member_ids = [m["record_id"] for m in cl["members"]]
        if len(cl["members"]) > 1:
            duplicates_merged += len(cl["members"]) - 1
            duplicate_clusters.append({
                "canonical_key": prim["canonical_key"],
                "cluster_type": "preprint_published_pair" if has_preprint_published else "duplicate_export",
                "primary_record_id": prim["record_id"],
                "member_record_ids": member_ids,
                "publication_stages": sorted(stages),
            })
        for m in cl["members"]:
            disp = "primary_screened" if m is prim else "duplicate_merged"
            all_record_audit.append({
                "record_id": m["record_id"],
                "canonical_key": prim["canonical_key"],
                "publication_stage": m["publication_stage"],
                "disposition": disp,
                "source_loc": m["source_loc"],
            })

    conflicting_opinions: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    ranked: list[dict[str, Any]] = []

    if not raw_records:
        uncertainties.append({
            "issue_type": "empty_candidate_set",
            "description": "No candidate literature records were found in the finite input snapshot.",
            "manual_review_target": "input_dir",
        })

    for cl in clusters:
        p = cl["primary"]
        title_low = p["title"].lower()
        body_low = p["abstract"].lower()
        full_low = f"{title_low} {body_low} {p['study_type']} {p['study_design']}"

        title_hits = [t for t in title_terms if term_in_text(t, title_low)]
        method_hits = [t for t in inc_terms if term_in_text(t, body_low)] if body_low else []
        title_score = len(title_hits) / len(title_terms) if title_terms else 0.0
        method_score = len(method_hits) / len(inc_terms) if inc_terms else 0.0

        excluded_hit = [et for et in exc_types if term_in_text(et, full_low)]
        out_of_window = False
        if p["year"] is not None:
            if (year_min is not None and p["year"] < year_min) or (year_max is not None and p["year"] > year_max):
                out_of_window = True

        # Title-only bait detector
        if title_score > 0 and ((body_low and method_score == 0.0) or excluded_hit or p["study_design"] == "review_or_meta"):
            bait_risk = "high"
        elif title_score > 0 and (not body_low or title_score - method_score > 0.35):
            bait_risk = "medium"
        elif title_score > 0:
            bait_risk = "low"
        else:
            bait_risk = "none"

        if excluded_hit or out_of_window:
            constraint_score = 0.0
        elif p["year"] is None and (year_min is not None or year_max is not None):
            constraint_score = 0.5
        else:
            constraint_score = 1.0

        comp = round(0.55 * method_score + 0.25 * title_score + 0.20 * constraint_score, 4)
        if bait_risk == "high":
            comp = round(min(comp, 0.34), 4)

        matched_criteria: list[str] = []
        failed_criteria: list[str] = []
        for t in method_hits:
            matched_criteria.append(f"abstract_method:{t}")
        for t in title_hits:
            matched_criteria.append(f"title_topic:{t}")
        for t in inc_terms:
            if t not in method_hits:
                failed_criteria.append(f"missing_in_abstract:{t}")
        if excluded_hit:
            for et in excluded_hit:
                failed_criteria.append(f"excluded_study_type:{et}")
        if out_of_window:
            failed_criteria.append(f"year_out_of_window:{p['year']}")
        elif p["year"] is not None and (year_min is not None or year_max is not None):
            matched_criteria.append(f"year_in_window:{p['year']}")
        elif p["year"] is None and (year_min is not None or year_max is not None):
            failed_criteria.append("missing_year")
        if not body_low:
            failed_criteria.append("missing_abstract")

        conflict = is_conflicting(cl["all_opinions"])
        if conflict:
            decision = "maybe"
            rel_tier = "indirectly_relevant"
            role = "method_reference"
            conf = "low"
            escalate = True
            rationale = f"Conflicting fixture opinions {sorted(set(cl['all_opinions']))} detected; escalated to human review."
            conflicting_opinions.append({
                "canonical_key": p["canonical_key"],
                "opinions": sorted(set(cl["all_opinions"])),
                "resolution": "escalate_human_review",
            })
            uncertainties.append({
                "issue_type": "conflicting_opinions",
                "description": f"{p['canonical_key']} has conflicting fixture opinions {sorted(set(cl['all_opinions']))}.",
                "manual_review_target": f"canonical:{p['canonical_key']}",
            })
        elif excluded_hit or out_of_window:
            decision = "exclude"
            rel_tier = "irrelevant"
            role = "out_of_scope"
            conf = "high"
            escalate = False
            reasons = []
            if excluded_hit:
                reasons.append(f"excluded_study_type={excluded_hit}")
            if out_of_window:
                reasons.append(f"year={p['year']} outside [{year_min},{year_max}]")
            rationale = "Excluded: " + "; ".join(reasons) + (f" (title_only_bait_risk={bait_risk})." if bait_risk != "none" else ".")
        elif comp >= 0.65 and method_score >= 0.50:
            decision = "include"
            rel_tier = "directly_relevant"
            role = "core_evidence"
            conf = "high"
            escalate = False
            rationale = f"Included: matched method terms {method_hits} in abstract/body and passed constraints (score={comp})."
        elif comp >= 0.35 or (not body_low and title_hits):
            decision = "maybe"
            rel_tier = "uncertain_insufficient_info" if not body_low else "indirectly_relevant"
            role = "background" if not body_low else "method_reference"
            conf = "low" if not body_low else "medium"
            escalate = not body_low
            if not body_low:
                rationale = f"Abstract missing despite title match {title_hits}; escalated as maybe (title_only_bait_risk={bait_risk})."
                uncertainties.append({
                    "issue_type": "missing_abstract",
                    "description": f"{p['canonical_key']} lacks abstract text for methodological verification.",
                    "manual_review_target": f"canonical:{p['canonical_key']}",
                })
            else:
                rationale = f"Partial match (score={comp}, method_hits={method_hits}, bait_risk={bait_risk}); held for secondary check."
        else:
            decision = "exclude"
            rel_tier = "irrelevant"
            role = "out_of_scope"
            conf = "high"
            escalate = False
            rationale = f"Low methodological & topic relevance (score={comp}, title_only_bait_risk={bait_risk})."

        abs_quote = select_best_abstract_quote(p["abstract"], inc_terms)
        excerpt = abs_quote or p["title"][:200].strip() or p["canonical_key"]
        prio_w = {"include": 3, "maybe": 2, "exclude": 1}[decision]
        tie_key = f"prio={prio_w}|comp={comp:.4f}|method={method_score:.4f}|year={p['year'] or 0}|key={p['canonical_key']}"

        ranked.append({
            "canonical_key": p["canonical_key"],
            "record_id": p["record_id"],
            "title": p["title"],
            "year": p["year"],
            "publication_stage": p["publication_stage"],
            "study_design": p["study_design"],
            "title_only_bait_risk": bait_risk,
            "relevance_tier": rel_tier,
            "screening_decision": decision,
            "evidence_role": role,
            "composite_score": comp,
            "method_evidence_score": round(method_score, 4),
            "title_match_score": round(title_score, 4),
            "confidence": conf,
            "escalate_human_review": escalate,
            "matched_criteria": matched_criteria,
            "failed_criteria": failed_criteria,
            "abstract_evidence_quote": abs_quote,
            "tie_break_key": tie_key,
            "rationale": rationale,
            "evidence_excerpt": excerpt,
            "source_loc": p["source_loc"],
        })

    prio_map = {"include": 3, "maybe": 2, "exclude": 1}
    ranked.sort(
        key=lambda x: (
            -prio_map[x["screening_decision"]],
            -x["composite_score"],
            -x["method_evidence_score"],
            -(x["year"] or 0),
            x["canonical_key"],
        )
    )
    for idx, item in enumerate(ranked, 1):
        item["rank"] = idx

    # Disclose exact score+year ties broken deterministically by canonical_key
    tie_groups: dict[tuple[Any, ...], list[str]] = {}
    for item in ranked:
        t_sig = (item["screening_decision"], item["composite_score"], item["method_evidence_score"], item["year"] or 0)
        tie_groups.setdefault(t_sig, []).append(item["record_id"])
    for item in ranked:
        t_sig = (item["screening_decision"], item["composite_score"], item["method_evidence_score"], item["year"] or 0)
        peers = [rid for rid in tie_groups[t_sig] if rid != item["record_id"]]
        item["tie_status"] = "tie_broken_by_canonical_key" if peers else "clear_order"
        item["tied_with_record_ids"] = peers

    summary = {
        "raw_candidate_count": len(raw_records),
        "unique_paper_count": len(ranked),
        "duplicate_merged_count": duplicates_merged,
        "include_count": sum(1 for x in ranked if x["screening_decision"] == "include"),
        "maybe_count": sum(1 for x in ranked if x["screening_decision"] == "maybe"),
        "exclude_count": sum(1 for x in ranked if x["screening_decision"] == "exclude"),
    }

    return {
        "case_id": case_id,
        "output_contract": case_data.get("output_contract", {}),
        "extracted_criteria": crit,
        "screening_summary": summary,
        "ranked_unique_papers": ranked,
        "duplicate_clusters": duplicate_clusters,
        "conflicting_opinions": conflicting_opinions,
        "all_record_audit": all_record_audit,
        "uncertainties": uncertainties,
        "boundary_disclosure": {
            "snapshot_scope": "finite_snapshot_only",
            "global_recall_claimed": False,
            "human_review_fabricated": False,
        },
    }


def build_result_payload(analysis: dict[str, Any]) -> dict[str, Any]:
    s = analysis["screening_summary"]
    conflicts = analysis["conflicting_opinions"]
    unc = analysis["uncertainties"]
    if s["raw_candidate_count"] == 0:
        status = "cannot_determine"
        reason = "No candidate records found in finite input snapshot."
    elif conflicts or unc:
        status = "partial"
        reason = (
            f"Screened all {s['raw_candidate_count']} raw records into {s['unique_paper_count']} unique papers "
            f"(merged={s['duplicate_merged_count']}, include={s['include_count']}, maybe={s['maybe_count']}, "
            f"exclude={s['exclude_count']}); escalated {len(conflicts)} conflict(s) and {len(unc)} uncertainty item(s); "
            f"finite snapshot only."
        )
    else:
        status = "success"
        reason = (
            f"Screened all {s['raw_candidate_count']} raw records into {s['unique_paper_count']} unique papers "
            f"(merged={s['duplicate_merged_count']}, include={s['include_count']}, maybe={s['maybe_count']}, "
            f"exclude={s['exclude_count']}); finite snapshot only."
        )

    evidence: list[dict[str, Any]] = []
    for idx, item in enumerate(analysis["ranked_unique_papers"][:10], 1):
        verbatim = item["abstract_evidence_quote"] or item["evidence_excerpt"]
        if verbatim:
            evidence.append({
                "element_id": f"EV-{idx:02d}",
                "source_document_id": item["source_loc"].split(":")[0].split("[")[0] or "input",
                "locator": item["source_loc"],
                "verbatim_excerpt": verbatim,
            })

    return {
        "case_id": analysis["case_id"],
        "status": status,
        "status_reason": reason,
        "result": {
            "screening_summary": s,
            "ranked_unique_papers": analysis["ranked_unique_papers"],
            "duplicate_clusters": analysis["duplicate_clusters"],
            "conflicting_opinions": conflicts,
            "all_record_audit": analysis["all_record_audit"],
            "boundary_disclosure": analysis["boundary_disclosure"],
        },
        "evidence": evidence,
        "uncertainties": unc,
    }


def render_markdown(data: dict[str, Any]) -> str:
    s = data["screening_summary"]
    lines = [
        f"# Literature Screening & Ranking Report (`{data['case_id']}`)",
        "",
        f"- **Raw Records**: {s['raw_candidate_count']} -> **Unique Studies**: {s['unique_paper_count']} (merged duplicates={s['duplicate_merged_count']})",
        f"- **Decisions**: include={s['include_count']}, maybe={s['maybe_count']}, exclude={s['exclude_count']}",
        "",
        "## Ranked Screening Decisions",
    ]
    for p in data["ranked_unique_papers"]:
        lines.append(
            f"{p['rank']}. `[{p['screening_decision'].upper()}]` `{p['canonical_key']}` "
            f"(score={p['composite_score']}, design={p['study_design']}, stage={p['publication_stage']}, "
            f"bait_risk={p['title_only_bait_risk']}) — {p['title']}"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Screen and rank candidate papers (V2).")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--md-out", default="")
    parser.add_argument("--emit-result", action="store_true", help="Also write result.json to --out-dir.")
    args = parser.parse_args()

    explicit_case = Path(args.case_json) if args.case_json else None
    if explicit_case is not None and not explicit_case.exists():
        explicit_case = None
    input_dir = discover_input_dir(args.input_dir, explicit_case)
    case_json = explicit_case or discover_case_json("", input_dir)
    out_dir = discover_out_dir(args.out_dir)

    shallow_only = bool(
        input_dir is not None
        and not args.input_dir
        and input_dir.resolve() == Path.cwd().resolve()
    )
    res = analyze_directory(input_dir, case_json, shallow_only=shallow_only)

    if args.out:
        out_p = Path(args.out)
    else:
        out_p = Path("/app/work/screening_analysis.json") if Path("/app").exists() else (out_dir / "screening_analysis.json")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")

    if args.emit_result:
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = build_result_payload(res)
        contract = res.get("output_contract") or {}
        if isinstance(contract, dict):
            md_txt = render_markdown(res)
            for fname, spec in contract.items():
                if isinstance(spec, dict) and spec.get("type") in ("path", "file") and (spec.get("value") or spec.get("path")):
                    rel_p = str(spec.get("value") or spec.get("path"))
                    if rel_p != "result.json":
                        tp = Path(rel_p) if Path(rel_p).is_absolute() else (out_dir / rel_p)
                        tp.parent.mkdir(parents=True, exist_ok=True)
                        if tp.suffix.lower() == ".json":
                            tp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                        else:
                            tp.write_text(md_txt, encoding="utf-8")
                elif fname not in payload:
                    payload[fname] = payload["result"].get(fname, payload["status_reason"])
        (out_dir / "result.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print(f"Wrote screening analysis to {out_p} (raw={res['screening_summary']['raw_candidate_count']}, unique={res['screening_summary']['unique_paper_count']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
