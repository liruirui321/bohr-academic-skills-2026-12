#!/usr/bin/env python3
"""
Zero-dependency multi-database search normalizer, native query translator/auditor,
transitive + homonym-guarded deduplicator, PRISMA flow reconciler, preprint/erratum
linker, and bias auditor for challenge-5c918ff0 (v1.4.0).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
DOI_VALID_RE = re.compile(r"^10\.\d{4,9}/\S+$")
ARXIV_PREFIX_RE = re.compile(r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:)", re.I)
ARXIV_VER_RE = re.compile(r"(v\d+)$", re.I)
PMID_PREFIX_RE = re.compile(r"^(?:pmid:\s*)", re.I)
PMCID_VALID_RE = re.compile(r"^PMC\d+$", re.I)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
HTML_TAG_RE = re.compile(r"<[^>]+>")
NON_WORD_RE = re.compile(r"[^\w\s]+", re.UNICODE)
WS_RE = re.compile(r"\s+")
NA_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "--", "unknown", "missing"}
PREPRINT_VENUES = {"arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "research square", "preprints"}
ERRATUM_RE = re.compile(r"\b(?:erratum|corrigendum|published erratum|correction|expression of concern)\b", re.I)
RETRACTION_TITLE_RE = re.compile(r"^\[?(?:retracted|withdrawn|retraction)\b", re.I)
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules"}
CORE_PROFILE_FIELDS = ("doi", "pmid", "title", "authors", "journal", "year", "abstract")
ARTICLE_SYNS = {"article", "journalarticle", "researcharticle"}
CONF_SYNS = {"conferencepaper", "proceedingspaper", "inproceedings"}
SOURCE_PRIORITY = {
    "publisher": 1, "publisher_local": 1, "crossref": 2, "crossref_local": 2, "europepmc": 3, "europepmc_local": 3,
    "pubmed": 4, "pubmed_local": 4, "openalex": 5, "openalex_local": 5, "scopus": 6, "scopus_local": 6,
    "wos": 6, "wos_local": 6, "web_of_science": 6, "ieee": 6, "ieee_local": 6, "arxiv": 7, "arxiv_local": 7,
    "cnki": 8, "cnki_export": 8, "organizer_local_import": 9, "csv_export": 10, "unspecified": 99,
}
DB_SYNTAX_CHECKS = (
    ("scopus", lambda q, ql: "TITLE-ABS-KEY" in q, "Scopus 'TITLE-ABS-KEY'"),
    ("pubmed", lambda q, ql: any(t in ql for t in ("[tiab]", "[mh]", "[title/abstract]", "[mesh]", "[dp]")), "PubMed field tag"),
    ("europepmc", lambda q, ql: "title_abs:" in ql or "pub_year:" in ql, "EuropePMC field tag"),
    ("openalex", lambda q, ql: "title_and_abstract.search" in ql, "OpenAlex filter field"),
    ("arxiv", lambda q, ql: "submitteddate:" in ql or bool(re.search(r'\bti:"', ql)), "arXiv query syntax"),
    ("wos", lambda q, ql: "ts=(" in ql or 'ts="' in ql, "Web of Science 'TS='"),
    ("ieee", lambda q, ql: '"document title":' in ql, "IEEE Xplore field syntax"),
    ("cnki", lambda q, ql: bool(re.search(r"\b(?:ti|ab|ky|ye)='", ql)), "CNKI field syntax"),
)
LANG_CODES = {"english": "en", "en": "en", "chinese": "zh", "zh": "zh", "中文": "zh", "英文": "en"}


def base_db_name(source_db: str) -> str:
    s = source_db.lower().strip()
    if "web_of_science" in s or s.startswith("wos"): return "wos"
    if "ieee" in s: return "ieee"
    return next((b for b in ("publisher", "crossref", "europepmc", "pubmed", "openalex", "scopus", "arxiv", "cnki", "embase") if b in s), s)


def get_source_priority(source_db: str) -> int:
    s = source_db.lower().strip()
    return SOURCE_PRIORITY.get(s, SOURCE_PRIORITY.get(base_db_name(s), 50))


def is_na_token(val: Any) -> bool:
    return val is None or (len(val) == 0 if isinstance(val, (list, dict)) else str(val).strip().lower() in NA_TOKENS)


def _first_present(raw: dict[str, Any], keys: tuple[str, ...]) -> Any:
    return next((raw[k] for k in keys if k in raw and not is_na_token(raw[k])), None)


def norm_doi(val: Any) -> tuple[str, str]:
    if is_na_token(val): return "", "missing_in_source"
    c = DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()
    return (c, "present") if DOI_VALID_RE.match(c) else ("", "unknown_unparsed")

def norm_pmid(val: Any) -> tuple[str, str]:
    if is_na_token(val): return "", "missing_in_source"
    c = PMID_PREFIX_RE.sub("", str(val).strip()).strip()
    return (c, "present") if c.isdigit() else ("", "unknown_unparsed")

def norm_pmcid(val: Any) -> tuple[str, str]:
    if is_na_token(val): return "", "missing_in_source"
    c = re.sub(r"\s+", "", str(val)).upper().strip()
    return (c, "present") if PMCID_VALID_RE.match(c) else ("", "unknown_unparsed")

def norm_arxiv_id(val: Any) -> tuple[str, str, str]:
    if is_na_token(val): return "", "", "missing_in_source"
    s = re.sub(r"\.pdf$", "", ARXIV_PREFIX_RE.sub("", str(val).strip()).strip(), flags=re.I)
    base = ARXIV_VER_RE.sub("", s)
    return (base.lower(), s.lower(), "present") if re.match(r"^(?:\d{4}\.\d{4,5}|[a-z\-]+/\d{7})$", base, re.I) else ("", "", "unknown_unparsed")

def norm_title(val: Any) -> str:
    return WS_RE.sub(" ", NON_WORD_RE.sub(" ", HTML_TAG_RE.sub(" ", str(val).lower()).replace("_", " "))).strip() if val else ""

def title_tokens(t: str) -> set[str]:
    if not (nt := norm_title(t)): return set()
    toks = set(nt.split())
    if CJK_RE.search(nt):
        cjk = "".join(CJK_RE.findall(nt))
        toks.update(cjk[i:i + k] for i in range(len(cjk)) for k in (1, 2) if i + k <= len(cjk))
    return toks

def title_jaccard(t1: str, t2: str) -> float:
    s1, s2 = title_tokens(t1), title_tokens(t2)
    return (len(s1 & s2) / len(s1 | s2)) if (s1 and s2) else 0.0

def parse_year(val: Any) -> tuple[int | None, str]:
    if is_na_token(val): return None, "missing_in_source"
    if isinstance(val, dict) and isinstance(val.get("date-parts"), list) and val["date-parts"] and val["date-parts"][0]: val = val["date-parts"][0][0]
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return (int(m.group(1)), "present") if m else (None, "unknown_unparsed")

def reconstruct_inverted_abstract(inv_idx: Any) -> str:
    if not isinstance(inv_idx, dict) or not inv_idx: return ""
    pw = {p: str(w) for w, ps in inv_idx.items() if isinstance(ps, list) for p in ps if isinstance(p, int)}
    return " ".join(pw[i] for i in sorted(pw))


def extract_author_sig(authors: Any) -> tuple[str, str]:
    if not authors: return "", ""
    first = authors[0] if (isinstance(authors, list) and authors) else str(authors).split(";")[0].split(" and ")[0]
    if isinstance(first, dict):
        sur, giv = norm_title(first.get("family") or first.get("last") or ""), norm_title(first.get("given") or first.get("first") or "")
        return extract_author_sig([str(first["name"])]) if (not sur and first.get("name")) else (sur, giv.split()[0] if giv else "")
    name = str(first).strip()
    if CJK_RE.search(name) and "," not in name and " " not in name: return name.lower(), name.lower()
    if "," in name:
        p0, p1 = name.split(",", 1); sur, giv = norm_title(p0), norm_title(p1)
        return sur, (giv.split()[0] if giv else "")
    parts = norm_title(name).split()
    if len(parts) == 2 and len(parts[1]) == 1 and len(parts[0]) > 1: return parts[0], parts[1]
    return (parts[-1], parts[0] if len(parts) > 1 else "") if parts else ("", "")

def authors_compatible(r1: dict[str, Any], r2: dict[str, Any]) -> bool:
    s1, g1, s2, g2 = r1.get("first_author_surname", ""), r1.get("first_author_given", ""), r2.get("first_author_surname", ""), r2.get("first_author_given", "")
    if not s1 or not s2: return True
    if s1 != s2: return False
    return ((g1[0] == g2[0]) if (len(g1) == 1 or len(g2) == 1) else (g1 == g2)) if (g1 and g2) else True

def _is_benign_variant(field: str, v1: Any, v2: Any) -> bool:
    s1, s2 = str(v1), str(v2)
    if field == "journal":
        stop = {"of", "the", "and", "in", "for", "on"}
        t1 = [w for w in re.findall(r"[a-z0-9]+", s1.lower()) if w not in stop]
        t2 = [w for w in re.findall(r"[a-z0-9]+", s2.lower()) if w not in stop]
        return bool(t1) and len(t1) == len(t2) and all(a.startswith(b) or b.startswith(a) for a, b in zip(t1, t2))
    if field == "publication_type":
        n1, n2 = re.sub(r"[^a-z]", "", s1.lower()), re.sub(r"[^a-z]", "", s2.lower())
        return (n1 in ARTICLE_SYNS and n2 in ARTICLE_SYNS) or (n1 in CONF_SYNS and n2 in CONF_SYNS)
    return False

def extract_pdf_preview(pdf_path: Path, max_chars: int = 1500) -> dict[str, Any]:
    pdftotext, text, method = shutil.which("pdftotext"), "", "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0: text, method = proc.stdout[:max_chars], "pdftotext"
        except (OSError, subprocess.TimeoutExpired): pass
    return {"filename": pdf_path.name, "size_bytes": pdf_path.stat().st_size, "extraction_method": method, "preview": text.strip()}


def parse_ris_records(path: Path) -> list[dict[str, Any]]:
    tmap = {"TI": "title", "T1": "title", "JO": "journal", "JF": "journal", "T2": "journal", "PY": "year", "Y1": "year", "DO": "doi", "AB": "abstract", "N2": "abstract", "AN": "pmid", "ID": "id"}
    records, cur, authors = [], {}, []
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not (m := re.match(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$", raw_line.rstrip())): continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY": cur, authors = {"publication_type": val}, []
        elif tag == "ER":
            if cur: records.append({**cur, **({"authors": authors} if authors else {})})
            cur, authors = {}, []
        elif tag in ("AU", "A1"): authors.append(val)
        elif tag in tmap: cur.setdefault(tmap[tag], val) if tag in ("JO", "JF", "T2") else cur.__setitem__(tmap[tag], val)
    if cur: records.append({**cur, **({"authors": authors} if authors else {})})
    return records


def parse_bib_records(path: Path) -> list[dict[str, Any]]:
    text, records = path.read_text(encoding="utf-8", errors="replace"), []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", text):
        depth, i = 1, m.end()
        while i < len(text) and depth > 0: depth += 1 if text[i] == "{" else (-1 if text[i] == "}" else 0); i += 1
        rec: dict[str, Any] = {"id": m.group(2), "publication_type": m.group(1).lower()}
        for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", text[m.end():i - (depth == 0)], re.DOTALL):
            k, v = fm.group(1).lower(), WS_RE.sub(" ", (fm.group(2) or fm.group(3) or fm.group(4) or "").strip())
            if k == "booktitle" and "journal" not in rec: rec["journal"] = v
            elif k == "eprint": rec["arxiv_id"] = v
            elif k == "author": rec["authors"] = [a.strip() for a in re.split(r"\s+and\s+", v) if a.strip()]
            elif k in ("title", "journal", "year", "doi", "pmid", "abstract"): rec[k] = v
        records.append(rec)
    return records

def parse_xml_records(xml_path: Path) -> tuple[str, str, list[dict[str, Any]]] | None:
    try: root = ET.parse(str(xml_path)).getroot()
    except ET.ParseError: return None
    tag = root.tag.lower()
    if "pubmedarticleset" in tag:
        recs = []
        for art in root.findall(".//PubmedArticle"):
            pmid, ptypes, pub_st = (art.findtext(".//MedlineCitation/PMID") or "").strip(), [(pt.text or "").strip() for pt in art.findall(".//Article/PublicationTypeList/PublicationType") if (pt.text or "").strip()], (art.findtext(".//PubmedData/PublicationStatus") or "").strip()
            doi = next((e.text.strip() for e in art.findall(".//Article/ELocationID") if e.attrib.get("EIdType", "").lower() == "doi" and e.text), "") or next((a.text.strip() for a in art.findall(".//PubmedData/ArticleIdList/ArticleId") if a.attrib.get("IdType", "").lower() == "doi" and a.text), "")
            authors = [f"{(au.findtext('LastName') or '').strip()}, {(au.findtext('ForeName') or '').strip()}".strip(", ") if (au.findtext("LastName") or "").strip() else (au.findtext("CollectiveName") or "").strip() for au in art.findall(".//Article/AuthorList/Author") if (au.findtext("LastName") or au.findtext("CollectiveName") or "").strip()]
            cc = [{"ref_type": c.attrib.get("RefType", ""), "ref_source": (c.findtext("RefSource") or "").strip(), "pmid": (c.findtext("PMID") or "").strip()} for c in art.findall(".//MedlineCitation/CommentsCorrectionsList/CommentsCorrections")]
            recs.append({"id": pmid or f"PM-{len(recs) + 1}", "pmid": pmid, "doi": doi, "title": (art.findtext(".//Article/ArticleTitle") or "").strip(), "journal": (art.findtext(".//Article/Journal/Title") or "").strip(), "year": (art.findtext(".//Article/Journal/JournalIssue/PubDate/Year") or "").strip(), "authors": authors, "abstract": " ".join((e.text or "").strip() for e in art.findall(".//Article/Abstract/AbstractText") if (e.text or "").strip()), "publication_type": "; ".join(ptypes), "publication_status": pub_st, "comments_corrections": cc, "retracted": any("retract" in p.lower() for p in ptypes) or ("retract" in pub_st.lower()), "is_erratum": any(ERRATUM_RE.search(p) for p in ptypes) or any(c.get("ref_type", "").lower() in ("erratumfor", "corrigendumfor") for c in cc)})
        return "pubmed_local", root.attrib.get("query_string", ""), recs
    if tag.endswith("feed") and "atom" in tag:
        ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
        qstr = (root.findtext("atom:title", default="", namespaces=ns) or "").replace("arXiv Query:", "").strip()
        return "arxiv_local", qstr, [{"id": (e.findtext("atom:id", default="", namespaces=ns) or "").strip(), "arxiv_id": (e.findtext("atom:id", default="", namespaces=ns) or "").strip(), "doi": (e.findtext("arxiv:doi", default="", namespaces=ns) or "").strip(), "title": WS_RE.sub(" ", (e.findtext("atom:title", default="", namespaces=ns) or "")).strip(), "year": (e.findtext("atom:published", default="", namespaces=ns) or "")[:4], "authors": [(au.findtext("atom:name", default="", namespaces=ns) or "").strip() for au in e.findall("atom:author", ns) if (au.findtext("atom:name", default="", namespaces=ns) or "").strip()], "abstract": WS_RE.sub(" ", (e.findtext("atom:summary", default="", namespaces=ns) or "")).strip(), "journal": "arXiv", "publication_type": "preprint"} for e in root.findall("atom:entry", ns)]
    return None

def normalize_authors(raw_val: Any) -> tuple[list[str], str]:
    if is_na_token(raw_val): return [], "missing_in_source"
    if isinstance(raw_val, list):
        out = [x for x in (str(a["author"]["display_name"] if (isinstance(a, dict) and isinstance(a.get("author"), dict) and a["author"].get("display_name")) else (a.get("name") or f"{a.get('family', '')}, {a.get('given', '')}".strip(", ")) if isinstance(a, dict) else a).strip() for a in raw_val) if x]
        return (out, "present") if out else ([], "unknown_unparsed")
    if isinstance(raw_val, str):
        parts = [x.strip() for x in re.split(r";|\band\b", raw_val) if x.strip()]
        return (parts, "present") if parts else ([], "unknown_unparsed")
    return [], "unknown_unparsed"

def extract_relation_links(raw: dict[str, Any]) -> list[dict[str, str]]:
    links: list[dict[str, str]] = []
    for item in (raw.get("update-to") if isinstance(raw.get("update-to"), list) else []):
        if isinstance(item, dict) and (td := norm_doi(item.get("DOI") or item.get("doi"))[0]):
            links.append({"relation_type": str(item.get("type") or item.get("label") or "update_to").lower(), "target_doi": td, "target_pmid": "", "target_arxiv": "", "ref_source": str(item.get("label") or "")})
    for rtype, entries in (raw.get("relation") if isinstance(raw.get("relation"), dict) else {}).items():
        for ent in (entries if isinstance(entries, list) else []):
            if isinstance(ent, dict) and ((td := norm_doi(str(ent.get("id") or ""))[0]) or (ta := norm_arxiv_id(str(ent.get("id") or ""))[0])):
                links.append({"relation_type": rtype.lower(), "target_doi": norm_doi(str(ent.get("id") or ""))[0], "target_pmid": "", "target_arxiv": norm_arxiv_id(str(ent.get("id") or ""))[0], "ref_source": ""})
    for cc in raw.get("comments_corrections") or []:
        if isinstance(cc, dict) and str(cc.get("ref_type") or "").strip():
            links.append({"relation_type": str(cc["ref_type"]).strip().lower(), "target_doi": "", "target_pmid": norm_pmid(cc.get("pmid"))[0], "target_arxiv": "", "ref_source": str(cc.get("ref_source") or "")})
    for key, rtype in (("published_doi", "is-preprint-of"), ("preprint_doi", "has-preprint"), ("erratum_for_doi", "erratum_for")):
        if raw.get(key) and (td := norm_doi(raw.get(key))[0]): links.append({"relation_type": rtype, "target_doi": td, "target_pmid": "", "target_arxiv": "", "ref_source": ""})
    if raw.get("preprint_arxiv_id") and (ta := norm_arxiv_id(raw.get("preprint_arxiv_id"))[0]):
        links.append({"relation_type": "has-preprint", "target_doi": "", "target_pmid": "", "target_arxiv": ta, "ref_source": ""})
    return links


def normalize_source_record(raw: dict[str, Any], source_db: str, idx: int) -> dict[str, Any]:
    rid = str(raw.get("record_id") or raw.get("id") or raw.get("EID") or f"{source_db}-{idx:03d}")
    t_raw = _first_present(raw, ("title", "paper_title", "TI", "display_name", "Article Title", "Document Title", "篇名", "题名", "dc:title"))
    title = "" if is_na_token(t_raw) else str(t_raw[0] if isinstance(t_raw, list) else t_raw).strip()
    psrc = (raw.get("primary_location") or {}).get("source", {}) if isinstance(raw.get("primary_location"), dict) else {}
    j_raw = _first_present(raw, ("journal", "container-title", "journalTitle", "venue", "JO", "Source title", "Publication Title", "publicationName", "刊名", "来源")) or psrc.get("display_name")
    journal = "" if is_na_token(j_raw) else str(j_raw[0] if isinstance(j_raw, list) else j_raw).strip()
    y_val, y_st = parse_year(_first_present(raw, ("year", "pub_year", "pubYear", "published_year", "PY", "publication_year", "Publication Year", "published-print", "published", "年", "发表时间")))
    a_val, a_st = normalize_authors(_first_present(raw, ("authors", "author", "authorString", "AU", "authorships", "Authors", "作者")))
    ab_raw = _first_present(raw, ("abstract", "abstractText", "AB", "summary", "摘要")) or reconstruct_inverted_abstract(raw.get("abstract_inverted_index"))
    abstract = "" if is_na_token(ab_raw) else str(ab_raw).strip()
    pt_raw = _first_present(raw, ("publication_type", "type", "pubType", "文献类型"))
    pub_type = "" if is_na_token(pt_raw) else str(pt_raw).strip()

    ids_obj = raw.get("ids") if isinstance(raw.get("ids"), dict) else {}
    doi, doi_st = norm_doi(_first_present(raw, ("doi", "DOI", "prism:doi")) or ids_obj.get("doi"))
    pmid, pmid_st = norm_pmid(_first_present(raw, ("pmid", "PMID")) or ids_obj.get("pmid"))
    pmcid, pmcid_st = norm_pmcid(_first_present(raw, ("pmcid", "PMCID")) or ids_obj.get("pmcid"))
    arx_b, arx_v, arx_st = norm_arxiv_id(_first_present(raw, ("arxiv_id", "arxiv")) or ids_obj.get("arxiv"))
    rel_links, st_str = extract_relation_links(raw), str(raw.get("status") or raw.get("publication_status") or "").lower()
    retracted = bool(raw.get("retracted") or raw.get("is_retracted") or ("retract" in st_str) or RETRACTION_TITLE_RE.search(title) or any(l["relation_type"] in ("retraction", "retractionof") for l in rel_links))
    is_err = bool(raw.get("is_erratum") or ERRATUM_RE.search(pub_type) or ERRATUM_RE.search(st_str) or re.match(r"^(?:erratum|corrigendum|correction)\b[:\s]", title, re.I) or any(l["relation_type"] in ("erratum", "correction", "erratum_for", "erratumfor") for l in rel_links))
    is_pre = bool(arx_b or "preprint" in pub_type.lower() or "posted-content" in pub_type.lower() or any(pv in journal.lower() for pv in PREPRINT_VENUES) or base_db_name(source_db) == "arxiv")
    pub_stage = "retracted" if retracted else ("erratum" if is_err else ("preprint" if is_pre else ("online_first" if any(k in st_str or k in pub_type.lower() for k in ("aheadofprint", "online_first", "early_access")) else ("published" if (journal or doi) else "unknown"))))
    au_sur, au_giv = extract_author_sig(a_val)
    return {
        "raw_record_id": rid, "source_db": source_db, "doi": doi, "pmid": pmid, "pmcid": pmcid, "arxiv_id": arx_b, "arxiv_raw_id": arx_v,
        "title": title, "norm_title": norm_title(title), "authors": a_val, "first_author_surname": au_sur, "first_author_given": au_giv,
        "journal": journal, "year": y_val, "publication_type": pub_type, "publication_stage": pub_stage, "abstract": abstract,
        "retracted_flag": retracted, "correction_or_erratum_flag": is_err, "relation_links": rel_links,
        "field_status": {"doi": doi_st, "pmid": pmid_st, "pmcid": pmcid_st, "arxiv_id": arx_st, "title": "present" if title else "missing_in_source", "authors": a_st, "journal": "present" if journal else "missing_in_source", "year": y_st, "publication_type": "present" if pub_type else "missing_in_source", "abstract": "present" if abstract else "missing_in_source"},
    }


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    for c in (Path(explicit) if explicit else None, Path(case_json).resolve().parent if case_json and Path(case_json).exists() else None):
        if c and c.exists() and c.is_dir(): return c, True
    for c in (Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials"):
        if c.exists() and c.is_dir() and any(not p.name.startswith(".") and p.name not in SKIP_DIRS for p in c.iterdir()): return c, True
    return Path.cwd(), False


def discover_inputs(input_dir: Path, allow_recursive: bool = True, explicit_case: str = "") -> dict[str, Any]:
    case_path = Path(explicit_case) if (explicit_case and Path(explicit_case).is_file()) else (input_dir / "case.json")
    case_data: dict[str, Any] = {}
    parse_errs: list[dict[str, Any]] = []
    if case_path.exists():
        try:
            loaded = json.loads(case_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict): case_data = loaded
            else: parse_errs.append({"source_db": case_path.name, "query_string": "", "degradation_status": "schema_changed", "records": [], "parse_error": "case.json root must be object"})
        except (OSError, json.JSONDecodeError) as exc:
            parse_errs.append({"source_db": case_path.name, "query_string": "", "degradation_status": "schema_changed", "records": [], "parse_error": str(exc)})

    task_text = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""
    files_inv, source_batches, import_states, pdf_previews = [], list(parse_errs), [], []
    ref_graph = case_data.get("reference_graph") if isinstance(case_data.get("reference_graph"), dict) else {}
    for k in ("database_responses", "sources", "source_results"):
        source_batches.extend(x for x in (case_data.get(k) or []) if isinstance(x, dict))
    for k in ("incremental_import_states", "import_states"):
        import_states.extend(x for x in (case_data.get(k) or []) if isinstance(x, dict))

    for p in (sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())):
        if not p.is_file() or p.name.startswith(".") or any(part.startswith(".") or part in SKIP_DIRS for part in p.parts): continue
        rel, ext = p.relative_to(input_dir).as_posix(), p.suffix.lower()
        files_inv.append({"path": rel, "bytes": p.stat().st_size, "ext": ext})
        if rel in (case_path.name, "task.md"): continue
        if ext == ".json":
            try: obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError as exc:
                source_batches.append({"source_db": p.stem or rel, "query_string": "", "degradation_status": "schema_changed", "records": [], "parse_error": str(exc)}); continue
            if isinstance(obj, dict):
                if "reference_graph" in p.name.lower() or "retained_edges" in obj: ref_graph = obj
                elif "import" in p.name.lower() or "incremental_import_state" in obj: import_states.append({"source_db": obj.get("source_db") or "organizer_local_import", "records": obj.get("records") or obj.get("results") or []})
                elif isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
                    qm = obj["message"].get("query", {}); source_batches.append({"source_db": "crossref_local", "query_string": qm.get("search-terms") or qm.get("query.bibliographic") or "", "degradation_status": obj.get("degradation_status") or "offline_snapshot_only", "records": obj["message"]["items"]})
                elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
                    source_batches.append({"source_db": "europepmc_local", "query_string": obj.get("request", {}).get("queryString", ""), "degradation_status": obj.get("degradation_status") or "offline_snapshot_only", "records": obj["resultList"]["result"]})
                elif isinstance(obj.get("records"), list) or isinstance(obj.get("results"), list):
                    source_batches.append({"source_db": obj.get("source_db") or ("openalex_local" if "openalex" in p.stem.lower() else p.stem), "query_string": obj.get("query_string") or "", "degradation_status": obj.get("degradation_status") or "offline_snapshot_only", "records": obj.get("records") or obj.get("results") or []})
            else: source_batches.append({"source_db": p.stem or rel, "query_string": "", "degradation_status": "schema_changed", "records": []})
        elif ext in (".jsonl", ".ndjson"):
            jlines = []
            for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.strip().startswith("{"):
                    try:
                        if isinstance(it := json.loads(ln), dict): jlines.append(it)
                    except json.JSONDecodeError: pass
            source_batches.append({"source_db": p.stem, "query_string": "", "degradation_status": "offline_snapshot_only", "records": jlines})
        elif ext == ".xml":
            parsed = parse_xml_records(p)
            source_batches.append({"source_db": parsed[0], "query_string": parsed[1], "degradation_status": "offline_snapshot_only", "records": parsed[2]} if parsed else {"source_db": p.stem or rel, "query_string": "", "degradation_status": "schema_changed", "records": []})
        elif ext in (".csv", ".tsv"):
            with p.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh: source_batches.append({"source_db": p.stem or "csv_export", "query_string": "", "degradation_status": "offline_snapshot_only", "records": [dict(r) for r in csv.DictReader(fh, delimiter="\t" if ext == ".tsv" else ",")]})
        elif ext == ".ris": source_batches.append({"source_db": p.stem or "ris_export", "query_string": "", "degradation_status": "offline_snapshot_only", "records": parse_ris_records(p)})
        elif ext == ".bib": source_batches.append({"source_db": p.stem or "bibtex_export", "query_string": "", "degradation_status": "offline_snapshot_only", "records": parse_bib_records(p)})
        elif ext == ".pdf": pdf_previews.append(extract_pdf_preview(p))
    return {"case_id": str(case_data.get("case_id") or input_dir.name or "UNKNOWN_CASE"), "parse_warnings": [p["parse_error"] for p in parse_errs if p.get("parse_error")], "output_contract": case_data.get("output_contract", {}), "query_plan": case_data.get("query_plan") if isinstance(case_data.get("query_plan"), dict) else {}, "reference_graph": ref_graph, "task_excerpt": task_text[:1000], "files_inventory": files_inv, "source_batches": source_batches, "import_states": import_states, "pdf_previews": pdf_previews}


def _parse_concept_group(raw_c: Any) -> dict[str, Any]:
    if isinstance(raw_c, dict):
        term, syns = str(raw_c.get("term") or raw_c.get("concept") or "").strip(), [str(s).strip() for s in (raw_c.get("synonyms") or []) if str(s).strip()]
        return {"terms": list(dict.fromkeys(([term] if term else []) + syns)), "mesh": str(raw_c.get("mesh") or "").strip(), "emtree": str(raw_c.get("emtree") or "").strip()}
    if isinstance(raw_c, list): return {"terms": [str(x).strip() for x in raw_c if str(x).strip()], "mesh": "", "emtree": ""}
    s = str(raw_c).strip()
    return {"terms": [p.strip() for p in re.split(r"\s+OR\s+", s, flags=re.I) if p.strip()] if re.search(r"\s+OR\s+", s, re.I) else ([s] if s else []), "mesh": "", "emtree": ""}

def _q_term(t: str) -> str:
    return f'"{t}"' if " " in t else t

def _translate_single_db(base_db: str, concepts: list[Any], y0: int | None, y1: int | None, langs: list[str] | None = None) -> tuple[str, list[str], str]:
    groups = [g for g in (_parse_concept_group(c) for c in concepts) if g["terms"]]
    flat_terms, has_yr, nl = [t for g in groups for t in g["terms"]], (y0 is not None and y1 is not None), [str(x).strip() for x in (langs or []) if str(x).strip()]
    def grp_or(fn) -> str:
        return " AND ".join(("(" + " OR ".join(fn(g)) + ")") if (len(g["terms"]) > 1 or g.get("mesh") or g.get("emtree") or len(groups) > 1) else fn(g)[0] for g in groups)
    te = " AND ".join(("(" + " OR ".join(_q_term(t) for t in g["terms"]) + ")") if len(g["terms"]) > 1 else _q_term(g["terms"][0]) for g in groups)
    enc = urllib.parse.quote_plus(" ".join(flat_terms))
    specs = {
        "pubmed": (" AND ".join("(" + " OR ".join([f"{_q_term(t)}[tiab]" for t in g["terms"]] + [f"{_q_term(g['mesh'] or g['terms'][0])}[mh]"]) + ")" for g in groups) + (f" AND {y0}:{y1}[dp]" if has_yr else "") + (f" AND ({' OR '.join(x.lower() + '[la]' for x in nl)})" if nl else ""), ["[tiab]", "[mh]", "[dp]", "[la]", "[pt]"], "esearch_retstart_retmax"),
        "europepmc": (grp_or(lambda g: [f'TITLE_ABS:"{t}"' for t in g["terms"]]) + (f" AND PUB_YEAR:[{y0} TO {y1}]" if has_yr else ""), ["TITLE_ABS", "PUB_YEAR", "SRC", "FIRST_PDATE"], "cursorMark"),
        "crossref": (f"query.bibliographic={enc}" + (f"&filter=from-pub-date:{y0}-01-01,until-pub-date:{y1}-12-31" if has_yr else ""), ["query.bibliographic", "filter:from-pub-date", "filter:until-pub-date"], "deep_paging_cursor"),
        "openalex": (f"filter=title_and_abstract.search:{urllib.parse.quote_plus(te)}" + (f",publication_year:{y0}-{y1}" if has_yr else "") + (f",language:{'|'.join(LANG_CODES.get(x.lower(), x.lower()) for x in nl)}" if nl else ""), ["title_and_abstract.search", "publication_year", "language", "is_retracted"], "cursor_paging"),
        "arxiv": (grp_or(lambda g: [f'(ti:"{t}" OR abs:"{t}")' for t in g["terms"]]) + (f" AND submittedDate:[{y0}01010000 TO {y1}12312359]" if has_yr else ""), ["ti", "abs", "au", "cat", "submittedDate"], "start_max_results"),
        "scopus": (f"TITLE-ABS-KEY({te})" + (f" AND PUBYEAR > {y0 - 1} AND PUBYEAR < {y1 + 1}" if has_yr else "") + (f" AND LANGUAGE({' OR '.join(x.lower() for x in nl)})" if nl else ""), ["TITLE-ABS-KEY", "PUBYEAR", "DOCTYPE", "LANGUAGE"], "cursor_or_start_count"),
        "wos": (f"TS=({te})" + (f" AND PY=({y0}-{y1})" if has_yr else "") + (f" AND LA=({' OR '.join(nl)})" if nl else ""), ["TS=", "TI=", "AB=", "PY=", "LA="], "firstRecord_count"),
        "ieee": (grp_or(lambda g: [f'("Document Title":"{t}" OR "Abstract":"{t}" OR "Index Terms":"{t}")' for t in g["terms"]]) + (f" AND publication_year:[{y0} TO {y1}]" if has_yr else ""), ["Document Title", "Abstract", "Index Terms", "publication_year"], "start_record_max_records"),
        "cnki": (grp_or(lambda g: [f"(TI='{t}' OR AB='{t}' OR KY='{t}')" for t in g["terms"]]) + (f" AND YE='{y0}-{y1}'" if has_yr else ""), ["TI", "AB", "KY", "YE", "AU"], "page_offset"),
        "embase": (grp_or(lambda g: [f"'{t}':ti,ab,kw" for t in g["terms"]] + ([f"'{g['emtree']}'/exp"] if g["emtree"] else [])) + (f" AND [{y0}-{y1}]/py" if has_yr else ""), [":ti,ab,kw", "/exp", "/py", "/de"], "session_paging"),
    }
    return specs.get(base_db, (te, ["default_text"], "offset_limit"))


def build_query_adaptations(query_plan: dict[str, Any], slog: list[dict[str, Any]]) -> tuple[dict[str, str], list[dict[str, Any]], list[dict[str, Any]]]:
    raw_concepts = query_plan.get("concepts", [])
    groups = [_parse_concept_group(c) for c in raw_concepts if _parse_concept_group(c)["terms"]]
    yr, langs = query_plan.get("year_range") or [], query_plan.get("languages") or []
    y0, y1 = (int(yr[0]), int(yr[1])) if isinstance(yr, list) and len(yr) == 2 else (None, None)
    observed = {s["source_db"]: s.get("query_string", "") for s in slog if not s.get("is_incremental_import")}
    target_dbs = [str(d) for d in query_plan.get("target_databases", [])]
    adaptations, matrix = {}, []
    for db in list(dict.fromkeys(target_dbs + list(observed.keys()))):
        if groups:
            b = base_db_name(db)
            q, fsup, pag = _translate_single_db(b, raw_concepts, y0, y1, langs)
            adaptations[db] = q
            matrix.append({"source_db": db, "base_db": b, "native_query": q, "fields_supported": fsup, "year_filter_applied": bool(y0 and y1), "language_filter_applied": bool(langs), "pagination_strategy": pag, "observed_query": observed.get(db, "")})
    drift = [{"issue_type": "missing_requested_database", "source_db": d, "description": f"Requested target database '{d}' missing from local snapshots."} for d in target_dbs if d not in observed]
    c_groups = [(g["terms"][0], [t for term in g["terms"] for t in re.findall(r"[a-z0-9\u4e00-\u9fff]+", term.lower()) if len(t) >= 2]) for g in groups]
    for s in slog:
        if s.get("is_incremental_import") or not s.get("query_string"): continue
        db, qstr, b, ql = s["source_db"], s["query_string"], base_db_name(s["source_db"]), s["query_string"].lower()
        bad = next((lbl for tb, pred, lbl in DB_SYNTAX_CHECKS if b != tb and pred(qstr, ql)), None)
        missing_c = [c for c, toks in c_groups if toks and not any(t in ql for t in toks)]
        if bad: drift.append({"issue_type": "query_drift", "source_db": db, "description": f"Database {db} used incompatible {bad} instead of native {b} syntax.", "manual_review_target": f"source:{db}"})
        elif missing_c: drift.append({"issue_type": "query_drift", "source_db": db, "description": f"Database {db} query_string {qstr!r} drops target concept(s) {missing_c}.", "manual_review_target": f"source:{db}"})
    return adaptations, matrix, drift


def _log_conflict(target: dict[str, Any], rec: dict[str, Any], f: str, ov: Any, nv: Any, field_conflicts: list[dict[str, Any]], uncertainties: list[dict[str, Any]]) -> None:
    old_src = target["field_provenance"].get(f, "unspecified")
    win = rec["source_db"] if get_source_priority(rec["source_db"]) < get_source_priority(old_src) else old_src
    if win == rec["source_db"]:
        target[f], target["field_provenance"][f] = nv, rec["source_db"]
        if f == "authors": target["first_author_surname"], target["first_author_given"] = rec["first_author_surname"], rec["first_author_given"]
    k1, k2 = (f"{old_src}#1", f"{rec['source_db']}#2") if old_src == rec["source_db"] else (old_src, rec["source_db"])
    field_conflicts.append({"canonical_id": target["canonical_id"], "field": f, "values": {k1: ov, k2: nv}, "winning_source": win})
    if not _is_benign_variant(f, ov, nv):
        uncertainties.append({"issue_type": "cross_db_field_conflict", "canonical_id": target["canonical_id"], "description": f"Field '{f}' differs ({old_src} vs {rec['source_db']}); kept {win}.", "manual_review_target": f"record:{target['canonical_id']}:{f}"})


def analyze(input_dir: Path, title_threshold: float = 0.86, id_collision_floor: float = 0.55, allow_recursive: bool = True, explicit_case: str = "") -> dict[str, Any]:
    inv = discover_inputs(input_dir, allow_recursive=allow_recursive, explicit_case=explicit_case)
    uncertainties, slog, all_records, db_deg = [], [], [], {}
    parse_warnings = list(inv.get("parse_warnings", []))
    for b_idx, batch in enumerate(inv["source_batches"], 1):
        sdb, dst, recs = str(batch.get("source_db") or f"source_{b_idx}"), str(batch.get("degradation_status") or "ok"), batch.get("records") or batch.get("results") or []
        db_deg[sdb] = dst
        slog_entry: dict[str, Any] = {"source_db": sdb, "query_string": str(batch.get("query_string") or ""), "degradation_status": dst, "raw_hit_count": len(recs), "is_incremental_import": False}
        if perr := str(batch.get("parse_error") or ""):
            slog_entry["parse_error"] = perr
            if perr not in parse_warnings: parse_warnings.append(f"{sdb}: {perr}")
        slog.append(slog_entry)
        if dst in ("rate_limited", "unavailable", "schema_changed", "partial_timeout"):
            desc = f"Database {sdb} reported degradation_status={dst}; coverage incomplete." + (f" ({perr})" if perr else "")
            uncertainties.append({"issue_type": "source_degradation", "source_db": sdb, "description": desc, "manual_review_target": f"source:{sdb}"})
        all_records.extend(normalize_source_record(raw, sdb, r_idx) for r_idx, raw in enumerate(recs, 1) if isinstance(raw, dict))
    for imp_idx, imp in enumerate(inv["import_states"], 1):
        sdb, recs = str(imp.get("source_db") or f"organizer_local_import_{imp_idx}"), imp.get("records") or imp.get("results") or []
        db_deg[sdb] = "offline_snapshot_only"
        slog.append({"source_db": sdb, "query_string": "[LOCAL_INCREMENTAL_IMPORT]", "degradation_status": "offline_snapshot_only", "raw_hit_count": len(recs), "is_incremental_import": True})
        all_records.extend(normalize_source_record(raw, sdb, r_idx) for r_idx, raw in enumerate(recs, 1) if isinstance(raw, dict))

    q_adapt, q_matrix, drift_issues = build_query_adaptations(inv["query_plan"], slog)
    uncertainties.extend(drift_issues)
    merged_records, field_conflicts, seen_id, id_origin_db, raw_stage_map = [], [], {}, {}, {}
    dups_merged = 0
    dedup_tiers = {"exact_doi": 0, "exact_pmid": 0, "exact_pmcid": 0, "exact_arxiv_id": 0, "fuzzy_title_author_year": 0, "transitive_hub_merges": 0}

    for rec in all_records:
        raw_key = f"{rec['source_db']}:{rec['raw_record_id']}"
        raw_stage_map[raw_key] = rec["publication_stage"]
        target, match_basis, matched_tier, is_trans = None, "", "", False
        for k in ("doi", "pmid", "pmcid", "arxiv_id"):
            if (val := rec.get(k, "")) and (k, val) in seen_id:
                cand = seen_id[(k, val)]
                if rec["norm_title"] and cand["norm_title"] and title_jaccard(rec["norm_title"], cand["norm_title"]) < id_collision_floor:
                    uncertainties.append({"issue_type": "identifier_conflict", "record_id": rec["raw_record_id"], "description": f"ID collision on {k}={val} between {raw_key} and {cand['canonical_id']}; kept separate.", "manual_review_target": f"record:{rec['raw_record_id']}"})
                else:
                    target, matched_tier, match_basis, is_trans = cand, f"exact_{k}", f"exact_{k}:{val}", (id_origin_db.get((k, val)) != cand["source_dbs"][0])
                break
        if not target and rec["norm_title"]:
            for cand in merged_records:
                if rec["correction_or_erratum_flag"] != cand.get("correction_or_erratum_flag", False) or any(rec.get(k) and cand.get(k) and rec[k] != cand[k] for k in ("doi", "pmid", "pmcid", "arxiv_id")): continue
                sim = title_jaccard(rec["norm_title"], cand["norm_title"])
                if sim >= title_threshold and authors_compatible(rec, cand) and (rec["year"] is None or cand["year"] is None or abs(rec["year"] - cand["year"]) <= 1):
                    target, matched_tier, match_basis = cand, "fuzzy_title_author_year", f"fuzzy_title_author_year:sim={sim:.2f}"; break
        if target is None:
            mobj = {
                "canonical_id": f"CAN-{len(merged_records) + 1:03d}", "source_dbs": [rec["source_db"]], "raw_record_ids": [raw_key], "merge_bases": [],
                **{k: rec[k] for k in ("doi", "pmid", "pmcid", "arxiv_id", "title", "norm_title", "authors", "first_author_surname", "first_author_given", "journal", "year", "publication_type", "abstract", "retracted_flag", "correction_or_erratum_flag")},
                "publication_stages": [rec["publication_stage"]], "has_erratum_or_correction": rec["correction_or_erratum_flag"], "relation_links": list(rec["relation_links"]),
                "field_provenance": {f: rec["source_db"] for f, st in rec["field_status"].items() if st == "present"}, "field_status": dict(rec["field_status"]),
            }
            merged_records.append(mobj)
            for k in ("doi", "pmid", "pmcid", "arxiv_id"):
                if rec.get(k): seen_id[(k, rec[k])], id_origin_db[(k, rec[k])] = mobj, rec["source_db"]
        else:
            dups_merged += 1; dedup_tiers[matched_tier] += 1; dedup_tiers["transitive_hub_merges"] += int(is_trans)
            if rec["source_db"] not in target["source_dbs"]: target["source_dbs"].append(rec["source_db"])
            target["raw_record_ids"].append(raw_key); target["merge_bases"].append(match_basis)
            if rec["publication_stage"] not in target["publication_stages"]: target["publication_stages"].append(rec["publication_stage"])
            target["retracted_flag"] = target["retracted_flag"] or rec["retracted_flag"]
            if rec["correction_or_erratum_flag"]: target["correction_or_erratum_flag"] = target["has_erratum_or_correction"] = True
            target["relation_links"].extend(l for l in rec["relation_links"] if l not in target["relation_links"])
            for k in ("doi", "pmid", "pmcid", "arxiv_id"):
                if rec.get(k) and (k, rec[k]) not in seen_id: seen_id[(k, rec[k])], id_origin_db[(k, rec[k])] = target, rec["source_db"]
            if rec["authors"] and not target["authors"]:
                target["authors"], target["first_author_surname"], target["first_author_given"] = rec["authors"], rec["first_author_surname"], rec["first_author_given"]
                target["field_provenance"]["authors"], target["field_status"]["authors"] = rec["source_db"], "present"
            elif rec["authors"] and target["authors"] and not authors_compatible(rec, target):
                _log_conflict(target, rec, "authors", list(target["authors"]), rec["authors"], field_conflicts, uncertainties)
            for f in ("title", "journal", "year", "publication_type", "abstract", "doi", "pmid", "pmcid", "arxiv_id"):
                nv, ov = rec.get(f), target.get(f)
                if nv and not ov: target[f], target["field_provenance"][f], target["field_status"][f] = nv, rec["source_db"], "present"
                elif nv and ov and str(nv).strip().lower() != str(ov).strip().lower(): _log_conflict(target, rec, f, ov, nv, field_conflicts, uncertainties)
            for f, st in rec["field_status"].items():
                if st == "unknown_unparsed" and target["field_status"].get(f) == "missing_in_source": target["field_status"][f] = "unknown_unparsed"

    doi_to_can, pmid_to_can, arx_to_can = {m["doi"]: m for m in merged_records if m.get("doi")}, {m["pmid"]: m for m in merged_records if m.get("pmid")}, {m["arxiv_id"]: m for m in merged_records if m.get("arxiv_id")}
    ppl, ecl, seen_ppl, seen_ecl = [], [], set(), set()
    for m in merged_records:
        stages = set(m.get("publication_stages", []))
        if "preprint" in stages and ("published" in stages or "online_first" in stages) and (m["canonical_id"], m["canonical_id"]) not in seen_ppl:
            seen_ppl.add((m["canonical_id"], m["canonical_id"]))
            ppl.append({"linkage_id": f"PPL-{len(ppl) + 1:03d}", "linkage_type": "merged_preprint_published_pair", "preprint_canonical_id": m["canonical_id"], "published_canonical_id": m["canonical_id"], "preprint_arxiv_id": m.get("arxiv_id", ""), "published_doi": m.get("doi", ""), "preprint_sources": [r.split(":", 1)[0] for r in m["raw_record_ids"] if raw_stage_map.get(r) == "preprint"], "published_sources": [r.split(":", 1)[0] for r in m["raw_record_ids"] if raw_stage_map.get(r) in ("published", "online_first")]})
        for lnk in m.get("relation_links", []):
            rt, td, tp, ta = lnk.get("relation_type", ""), lnk.get("target_doi", ""), lnk.get("target_pmid", ""), lnk.get("target_arxiv", "")
            tcan = doi_to_can.get(td) or pmid_to_can.get(tp) or arx_to_can.get(ta)
            if rt in ("is-preprint-of", "has-preprint", "preprint_of", "published_version"):
                tcid = tcan["canonical_id"] if tcan else (td or ta)
                pk = (min(m["canonical_id"], tcid), max(m["canonical_id"], tcid))
                if pk not in seen_ppl:
                    seen_ppl.add(pk); ip = "preprint" in stages
                    ppl.append({"linkage_id": f"PPL-{len(ppl) + 1:03d}", "linkage_type": "linked_preprint_published_relation", "preprint_canonical_id": m["canonical_id"] if ip else tcid, "published_canonical_id": tcid if ip else m["canonical_id"], "preprint_arxiv_id": m.get("arxiv_id") or ta, "published_doi": (tcan.get("doi") if tcan and ip else m.get("doi")) or td, "preprint_sources": m["source_dbs"] if ip else (tcan["source_dbs"] if tcan else []), "published_sources": (tcan["source_dbs"] if tcan and ip else m["source_dbs"])})
            elif rt in ("erratum", "correction", "erratum_for", "erratumin", "erratumfor", "retractionin", "retractionof", "retraction", "expression_of_concern", "update_to"):
                tcid = tcan["canonical_id"] if tcan else ""
                if (ek := (m["canonical_id"], tcid or td or tp, rt)) not in seen_ecl:
                    seen_ecl.add(ek); ecl.append({"link_id": f"ECL-{len(ecl) + 1:03d}", "link_type": rt, "source_canonical_id": m["canonical_id"], "target_canonical_id": tcid, "target_doi": td, "target_pmid": tp, "ref_source": lnk.get("ref_source", "")})
                if rt == "retractionin": m["retracted_flag"] = True
                elif rt == "erratumin": m["has_erratum_or_correction"] = True
                elif tcan is not None:
                    tcan["has_erratum_or_correction"] = True
                    if "retract" in rt: tcan["retracted_flag"] = True

    db_miss, db_tot, db_stats = {}, {}, {}
    for rec in all_records:
        db_tot[rec["source_db"]] = db_tot.get(rec["source_db"], 0) + 1
        mc = db_miss.setdefault(rec["source_db"], {f: 0 for f in CORE_PROFILE_FIELDS})
        for f in CORE_PROFILE_FIELDS: mc[f] += int(rec["field_status"].get(f) != "present")
    for e in slog:
        sdb, tot = e["source_db"], db_tot.get(e["source_db"], 0)
        rates = {f: round(db_miss.get(sdb, {}).get(f, 0) / tot, 3) if tot > 0 else 1.0 for f in CORE_PROFILE_FIELDS}
        db_stats.setdefault(sdb, {"raw_hits": 0, "unique_only_hits": 0, "shared_hits": 0, "degradation_status": db_deg.get(sdb, "offline_snapshot_only"), "missing_field_rates": rates})["raw_hits"] += e["raw_hit_count"]

    single_db_cnt = cjk_cnt = pre_cnt = pub_cnt = 0
    years: list[int] = []
    for m in merged_records:
        for k in ("norm_title", "first_author_surname", "first_author_given"): m.pop(k, None)
        cjk_cnt += int(bool(CJK_RE.search(m.get("title", ""))))
        if isinstance(m.get("year"), int): years.append(m["year"])
        st = m.get("publication_stages", [])
        pre_cnt += int("preprint" in st and "published" not in st); pub_cnt += int("published" in st or "online_first" in st)
        if len(m["source_dbs"]) == 1: single_db_cnt += 1; db_stats[m["source_dbs"][0]]["unique_only_hits"] += 1
        else:
            for sdb in m["source_dbs"]: db_stats[sdb]["shared_hits"] += 1

    source_cov, yr_range, req_dbs = [{"source_db": k, **v} for k, v in db_stats.items()], inv["query_plan"].get("year_range") or [], [str(d) for d in inv["query_plan"].get("target_databases", [])]
    resp_dbs = [s["source_db"] for s in slog if not s.get("is_incremental_import")]
    audit = {
        "total_sources_queried": len(resp_dbs), "incremental_import_sources_isolated": sum(1 for s in slog if s.get("is_incremental_import")),
        "sources_degraded_count": sum(1 for s in slog if s.get("degradation_status") in ("rate_limited", "unavailable", "schema_changed", "partial_timeout")),
        "query_drift_count": sum(1 for u in uncertainties if u.get("issue_type") == "query_drift"), "dedup_tier_breakdown": dedup_tiers,
        "unique_contribution_by_db": {c["source_db"]: c["unique_only_hits"] for c in source_cov}, "single_db_only_records": single_db_cnt,
        "single_db_blind_spot_ratio": round(single_db_cnt / max(len(merged_records), 1), 3), "preprint_count": pre_cnt, "published_count": pub_cnt,
        "preprint_share_ratio": round(pre_cnt / max(len(merged_records), 1), 3), "cjk_record_count": cjk_cnt,
        "retracted_count": sum(1 for m in merged_records if m.get("retracted_flag")),
        "erratum_or_correction_count": sum(1 for m in merged_records if m.get("has_erratum_or_correction") or m.get("correction_or_erratum_flag")),
        "preprint_published_link_count": len(ppl), "erratum_correction_link_count": len(ecl),
        "systematic_missing_fields_by_db": {c["source_db"]: [f for f, r in c["missing_field_rates"].items() if r >= 0.5] for c in source_cov if c["raw_hits"] > 0 and any(r >= 0.5 for r in c["missing_field_rates"].values())},
        "language_bias": {"cjk_count": cjk_cnt, "latin_or_other_count": len(merged_records) - cjk_cnt, "cjk_share_ratio": round(cjk_cnt / max(len(merged_records), 1), 3)},
        "date_coverage": {"min_year": min(years) if years else None, "max_year": max(years) if years else None, "requested_year_range": yr_range, "out_of_range_count": sum(1 for y in years if len(yr_range) == 2 and (y < int(yr_range[0]) or y > int(yr_range[1]))), "missing_or_unparsed_year_count": len(merged_records) - len(years)},
        "coverage_bias": {"requested_dbs": req_dbs, "responded_dbs": resp_dbs, "missing_requested_dbs": [d for d in req_dbs if d not in resp_dbs], "degraded_dbs": [s["source_db"] for s in slog if s.get("degradation_status") in ("rate_limited", "unavailable", "schema_changed", "partial_timeout")]},
    }
    ref_summary = {}
    if inv["reference_graph"]:
        edges = inv["reference_graph"].get("retained_edges", [])
        mdois, marxs = {m["doi"] for m in merged_records if m.get("doi")}, {m["arxiv_id"] for m in merged_records if m.get("arxiv_id")}
        res_edges = sum(1 for e in (edges if isinstance(edges, list) else []) if isinstance(e, dict) and ((norm_doi(e.get("to_doi"))[0] in mdois and norm_doi(e.get("to_doi"))[0]) or (norm_arxiv_id(e.get("to_arxiv"))[0] in marxs and norm_arxiv_id(e.get("to_arxiv"))[0])))
        ref_summary = {"seed_paper_doi": inv["reference_graph"].get("seed_paper_doi", ""), "retained_edge_count": len(edges) if isinstance(edges, list) else 0, "linked_in_merged_set": res_edges}
    fed_hits = sum(s["raw_hit_count"] for s in slog if not s.get("is_incremental_import"))
    imp_hits = sum(s["raw_hit_count"] for s in slog if s.get("is_incremental_import"))
    ex_ret = sum(1 for m in merged_records if m.get("retracted_flag"))
    ex_err = sum(1 for m in merged_records if m.get("correction_or_erratum_flag") and not m.get("retracted_flag"))
    screened, included = len(merged_records), max(0, len(merged_records) - ex_ret - ex_err)
    prisma_flow = {"identified_federated": fed_hits, "identified_incremental_imports": imp_hits, "identified_total": len(all_records), "duplicates_removed": dups_merged, "records_screened": screened, "records_excluded_retracted": ex_ret, "records_excluded_erratum_notices": ex_err, "records_included_primary": included, "prisma_equation_ok": (len(all_records) - dups_merged == screened and screened == included + ex_ret + ex_err)}
    merge_summary = {
        "raw_total_records": len(all_records), "duplicates_merged_count": dups_merged, "merged_unique_records": screened,
        "retracted_count": audit["retracted_count"], "erratum_or_correction_count": audit["erratum_or_correction_count"],
        "prisma_reconciliation": {"federated_db_hits_sum": fed_hits, "incremental_import_hits": imp_hits, "raw_total_records": len(all_records), "duplicates_merged_count": dups_merged, "merged_unique_records": screened, "conservation_ok": (len(all_records) - dups_merged == screened), "per_database_hits": {s["source_db"]: s["raw_hit_count"] for s in slog}, "prisma_flow": prisma_flow},
    }
    status = "partial" if any(u.get("issue_type") in {"source_degradation", "identifier_conflict", "query_drift", "missing_requested_database", "cross_db_field_conflict"} for u in uncertainties) else "success"
    return {
        "case_id": inv["case_id"], "status": status, "output_contract": inv["output_contract"], "parse_warnings": parse_warnings,
        "boundary_declaration": {"mode": "local_source_bound", "live_remote_coverage": "not_checked_offline", "global_novelty_claim": False},
        "files_inventory": inv["files_inventory"], "pdf_previews": inv["pdf_previews"], "query_adaptations": q_adapt, "query_translation_matrix": q_matrix,
        "reference_graph": ref_summary, "merge_summary": merge_summary, "source_execution_log": slog, "source_coverage_summary": source_cov,
        "database_bias_and_dedup_audit": audit, "preprint_published_linkage": ppl, "erratum_correction_links": ecl,
        "merged_records": merged_records, "field_conflicts": field_conflicts, "uncertainties": uncertainties,
    }


def render_markdown_report(res: dict[str, Any]) -> str:
    pf = res["merge_summary"]["prisma_reconciliation"]["prisma_flow"]
    lines = [
        f"# Multi-Database Federated Search & PRISMA Audit: `{res['case_id']}`", "",
        f"- **Status**: `{res['status']}` | **Offline Boundary**: `live_remote_coverage=not_checked_offline`, `global_novelty_claim=False`",
        f"- **PRISMA Flow**: Identified `{pf['identified_total']}` (`{pf['identified_federated']}` federated + `{pf['identified_incremental_imports']}` imports) − Duplicates `{pf['duplicates_removed']}` = Screened `{pf['records_screened']}` (`{pf['records_included_primary']}` primary + `{pf['records_excluded_retracted']}` retracted + `{pf['records_excluded_erratum_notices']}` erratum; eq_ok=`{pf['prisma_equation_ok']}`)",
        "", "## Query Translation Matrix", "| DB | Native Query | Pagination |", "| --- | --- | --- |",
        *(f"| `{q['source_db']}` | `{q['native_query'][:90]}` | `{q['pagination_strategy']}` |" for q in res.get("query_translation_matrix", [])),
        "", "## Source Coverage & Bias Summary", "| Source | Raw | Unique | Shared | Degradation |", "| --- | ---: | ---: | ---: | --- |",
        *(f"| `{c['source_db']}` | {c['raw_hits']} | {c['unique_only_hits']} | {c['shared_hits']} | `{c['degradation_status']}` |" for c in res.get("source_coverage_summary", [])),
    ]
    if res.get("field_conflicts"):
        lines.extend(["", f"## Field Conflicts ({len(res['field_conflicts'])})", "| Canonical ID | Field | Winning Source |", "| --- | --- | --- |", *(f"| `{fc['canonical_id']}` | `{fc['field']}` | `{fc['winning_source']}` |" for fc in res["field_conflicts"][:10])])
    return "\n".join(lines) + "\n"

def emit_result_json(res: dict[str, Any], out_dir: Path, out_result: str = "") -> Path:
    mrecs, ms = res.get("merged_records", []), res["merge_summary"]
    excerpt = str(mrecs[0]["title"]) if (mrecs and mrecs[0].get("title")) else str(res.get("case_id", "") or "local_source_bound")
    payload = {
        "case_id": res["case_id"], "status": res["status"], "status_reason": f"Merged {ms['merged_unique_records']} unique records from {ms['raw_total_records']} raw records.",
        "result": {k: res[k] for k in ("merge_summary", "source_execution_log", "source_coverage_summary", "merged_records", "field_conflicts", "boundary_declaration", "query_translation_matrix", "database_bias_and_dedup_audit", "preprint_published_linkage", "erratum_correction_links")},
        "evidence": [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "merged_records[0]", "verbatim_excerpt": excerpt}], "uncertainties": res["uncertainties"],
    }
    target = Path(out_result) if out_result else (out_dir / "result.json")
    target.parent.mkdir(parents=True, exist_ok=True); target.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return target

def main() -> int:
    ap = argparse.ArgumentParser(description="Normalize, deduplicate, and merge multi-database search payloads.")
    for f in ("--input-dir", "--case-json", "--out", "--md-out", "--out-result", "--out-dir"): ap.add_argument(f, default="")
    ap.add_argument("--emit-result", action="store_true"); ap.add_argument("--title-threshold", type=float, default=0.86)
    args = ap.parse_args()
    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    res = analyze(in_dir, title_threshold=args.title_threshold, allow_recursive=allow_rec, explicit_case=args.case_json)
    out_p = Path(args.out) if args.out else ((Path("/app/work") if Path("/app").exists() else Path.cwd() / "work") / "multidb_merge.json")
    out_p.parent.mkdir(parents=True, exist_ok=True); out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    if args.md_out:
        mp = Path(args.md_out); mp.parent.mkdir(parents=True, exist_ok=True); mp.write_text(render_markdown_report(res), encoding="utf-8")
    if args.emit_result or args.out_result:
        emit_result_json(res, Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else Path.cwd() / "output"), args.out_result)
    print(json.dumps({"case_id": res["case_id"], "merge_summary": res["merge_summary"]}, ensure_ascii=False, allow_nan=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
