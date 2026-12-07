#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) multi-database search normalizer,
cross-DB query syntax adapter/auditor, transitive deduplicator, preprint/erratum
linker, database bias auditor, conflict logger, and provenance merger for
challenge-5c918ff0.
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
NON_WORD_RE = re.compile(r"[^\w\s]+", re.UNICODE)
WS_RE = re.compile(r"\s+")
NA_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "--", "unknown", "missing"}
PREPRINT_VENUES = {"arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "research square", "preprints"}
ERRATUM_RE = re.compile(r"\b(?:erratum|corrigendum|published erratum|correction|expression of concern)\b", re.I)
RETRACTION_TITLE_RE = re.compile(r"^\[?(?:retracted|withdrawn|retraction)\b", re.I)

SOURCE_PRIORITY = {
    "publisher": 1,
    "publisher_local": 1,
    "crossref": 2,
    "crossref_local": 2,
    "europepmc": 3,
    "europepmc_local": 3,
    "pubmed": 4,
    "pubmed_local": 4,
    "openalex": 5,
    "openalex_local": 5,
    "scopus": 6,
    "scopus_local": 6,
    "arxiv": 7,
    "arxiv_local": 7,
    "cnki": 8,
    "cnki_export": 8,
    "organizer_local_import": 9,
    "csv_export": 10,
    "unspecified": 99,
}

CORE_PROFILE_FIELDS = ("doi", "pmid", "title", "authors", "journal", "year", "abstract")


def base_db_name(source_db: str) -> str:
    s = source_db.lower().strip()
    for b in ("publisher", "crossref", "europepmc", "pubmed", "openalex", "scopus", "arxiv", "cnki", "embase"):
        if b in s:
            return b
    return s


def get_source_priority(source_db: str) -> int:
    s = source_db.lower().strip()
    if s in SOURCE_PRIORITY:
        return SOURCE_PRIORITY[s]
    b = base_db_name(s)
    return SOURCE_PRIORITY.get(b, 50)


def is_na_token(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, (list, dict)):
        return len(val) == 0
    return str(val).strip().lower() in NA_TOKENS


def norm_doi(val: Any) -> tuple[str, str]:
    if is_na_token(val):
        return "", "missing_in_source"
    cleaned = DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()
    if not DOI_VALID_RE.match(cleaned):
        return "", "unknown_unparsed"
    return cleaned, "present"


def norm_pmid(val: Any) -> tuple[str, str]:
    if is_na_token(val):
        return "", "missing_in_source"
    cleaned = PMID_PREFIX_RE.sub("", str(val).strip()).strip()
    if cleaned.isdigit():
        return cleaned, "present"
    return "", "unknown_unparsed"


def norm_pmcid(val: Any) -> tuple[str, str]:
    if is_na_token(val):
        return "", "missing_in_source"
    cleaned = re.sub(r"\s+", "", str(val)).upper().strip()
    if PMCID_VALID_RE.match(cleaned):
        return cleaned, "present"
    return "", "unknown_unparsed"


def norm_arxiv_id(val: Any) -> tuple[str, str, str]:
    """Return (canonical_base_id, raw_versioned_id, status)."""
    if is_na_token(val):
        return "", "", "missing_in_source"
    s = ARXIV_PREFIX_RE.sub("", str(val).strip()).strip()
    s = re.sub(r"\.pdf$", "", s, flags=re.I)
    base = ARXIV_VER_RE.sub("", s)
    if re.match(r"^(?:\d{4}\.\d{4,5}|[a-z\-]+/\d{7})$", base, re.I):
        return base.lower(), s.lower(), "present"
    return "", "", "unknown_unparsed"


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = str(val).lower().replace("_", " ")
    s = NON_WORD_RE.sub(" ", s)
    return WS_RE.sub(" ", s).strip()


def title_tokens(t: str) -> set[str]:
    nt = norm_title(t)
    if not nt:
        return set()
    toks = set(nt.split())
    if CJK_RE.search(nt):
        cjk_chars = "".join(CJK_RE.findall(nt))
        for i in range(len(cjk_chars)):
            toks.add(cjk_chars[i])
            if i + 1 < len(cjk_chars):
                toks.add(cjk_chars[i:i + 2])
    return toks


def title_jaccard(t1: str, t2: str) -> float:
    s1 = title_tokens(t1)
    s2 = title_tokens(t2)
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def parse_year(val: Any) -> tuple[int | None, str]:
    if is_na_token(val):
        return None, "missing_in_source"
    if isinstance(val, dict):
        dp = val.get("date-parts")
        if isinstance(dp, list) and dp and isinstance(dp[0], list) and dp[0]:
            val = dp[0][0]
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    if not m:
        return None, "unknown_unparsed"
    return int(m.group(1)), "present"


def reconstruct_inverted_abstract(inv_idx: Any) -> str:
    if not isinstance(inv_idx, dict) or not inv_idx:
        return ""
    pos_words: dict[int, str] = {}
    for word, positions in inv_idx.items():
        if isinstance(positions, list):
            for pos in positions:
                if isinstance(pos, int):
                    pos_words[pos] = str(word)
    if not pos_words:
        return ""
    return " ".join(pos_words[i] for i in sorted(pos_words))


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
    if CJK_RE.search(name) and "," not in name and " " not in name:
        return name.lower()
    if "," in name:
        return norm_title(name.split(",", 1)[0])
    parts = norm_title(name).split()
    return parts[-1] if parts else ""


def extract_pdf_preview(pdf_path: Path, max_chars: int = 1500) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    text = ""
    method = "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                text = proc.stdout[:max_chars]
                method = "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {"filename": pdf_path.name, "size_bytes": pdf_path.stat().st_size, "extraction_method": method, "preview": text.strip()}


def load_tabular(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh, delimiter=delim)]


def parse_ris_records(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    authors: list[str] = []
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.rstrip()
        if not line:
            continue
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = {"publication_type": val}
            authors = []
        elif tag == "ER":
            if authors:
                cur["authors"] = authors
            if cur:
                records.append(cur)
            cur = {}
            authors = []
        elif tag in ("TI", "T1"):
            cur["title"] = val
        elif tag in ("AU", "A1"):
            authors.append(val)
        elif tag in ("JO", "JF", "T2"):
            cur.setdefault("journal", val)
        elif tag in ("PY", "Y1"):
            cur["year"] = val
        elif tag == "DO":
            cur["doi"] = val
        elif tag in ("AB", "N2"):
            cur["abstract"] = val
        elif tag == "AN":
            cur["pmid"] = val
        elif tag == "ID":
            cur["id"] = val
    if cur:
        if authors:
            cur["authors"] = authors
        records.append(cur)
    return records


def parse_bib_records(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    records: list[dict[str, Any]] = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", text):
        etype, citekey = m.group(1).lower(), m.group(2)
        start = m.end()
        depth = 1
        i = start
        while i < len(text) and depth > 0:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[start:i - 1] if depth == 0 else text[start:]
        rec: dict[str, Any] = {"id": citekey, "publication_type": etype}
        for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", body, re.DOTALL):
            k = fm.group(1).lower()
            v = (fm.group(2) or fm.group(3) or fm.group(4) or "").strip()
            v = WS_RE.sub(" ", v)
            if k in ("title", "journal", "booktitle", "year", "doi", "pmid", "eprint", "abstract"):
                if k == "booktitle" and "journal" not in rec:
                    rec["journal"] = v
                elif k == "eprint":
                    rec["arxiv_id"] = v
                else:
                    rec[k] = v
            elif k == "author":
                rec["authors"] = [a.strip() for a in re.split(r"\s+and\s+", v) if a.strip()]
        records.append(rec)
    return records


def parse_xml_records(xml_path: Path) -> tuple[str, str, list[dict[str, Any]]] | None:
    try:
        root = ET.parse(str(xml_path)).getroot()
    except ET.ParseError:
        return None
    tag = root.tag.lower()
    if "pubmedarticleset" in tag:
        qstr = root.attrib.get("query_string", "")
        recs: list[dict[str, Any]] = []
        for art in root.findall(".//PubmedArticle"):
            pmid = (art.findtext(".//MedlineCitation/PMID") or "").strip()
            title = (art.findtext(".//Article/ArticleTitle") or "").strip()
            journal = (art.findtext(".//Article/Journal/Title") or "").strip()
            year = (art.findtext(".//Article/Journal/JournalIssue/PubDate/Year") or "").strip()
            ab = " ".join(
                (el.text or "").strip()
                for el in art.findall(".//Article/Abstract/AbstractText")
                if (el.text or "").strip()
            )
            ptypes = [
                (pt.text or "").strip()
                for pt in art.findall(".//Article/PublicationTypeList/PublicationType")
                if (pt.text or "").strip()
            ]
            pub_status = (art.findtext(".//PubmedData/PublicationStatus") or "").strip()
            doi = ""
            for elid in art.findall(".//Article/ELocationID"):
                if elid.attrib.get("EIdType", "").lower() == "doi" and elid.text:
                    doi = elid.text.strip()
            if not doi:
                for aid in art.findall(".//PubmedData/ArticleIdList/ArticleId"):
                    if aid.attrib.get("IdType", "").lower() == "doi" and aid.text:
                        doi = aid.text.strip()
                        break
            authors: list[str] = []
            for au in art.findall(".//Article/AuthorList/Author"):
                ln = (au.findtext("LastName") or "").strip()
                fn = (au.findtext("ForeName") or "").strip()
                cn = (au.findtext("CollectiveName") or "").strip()
                if ln:
                    authors.append(f"{ln}, {fn}".strip(", "))
                elif cn:
                    authors.append(cn)
            cc_list: list[dict[str, str]] = []
            for cc in art.findall(".//MedlineCitation/CommentsCorrectionsList/CommentsCorrections"):
                cc_list.append({
                    "ref_type": cc.attrib.get("RefType", ""),
                    "ref_source": (cc.findtext("RefSource") or "").strip(),
                    "pmid": (cc.findtext("PMID") or "").strip(),
                })
            pt_join = "; ".join(ptypes)
            recs.append({
                "id": pmid or f"PM-{len(recs) + 1}",
                "pmid": pmid,
                "doi": doi,
                "title": title,
                "journal": journal,
                "year": year,
                "authors": authors,
                "abstract": ab,
                "publication_type": pt_join,
                "publication_status": pub_status,
                "comments_corrections": cc_list,
                "retracted": any("retract" in p.lower() for p in ptypes) or ("retract" in pub_status.lower()),
                "is_erratum": any(ERRATUM_RE.search(p) for p in ptypes) or any(
                    c.get("ref_type", "").lower() in ("erratumfor", "corrigendumfor") for c in cc_list
                ),
            })
        return "pubmed_local", qstr, recs

    if tag.endswith("feed") and "atom" in tag:
        ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
        q_title = (root.findtext("atom:title", default="", namespaces=ns) or "").strip()
        qstr = q_title.replace("arXiv Query:", "").strip()
        recs = []
        for ent in root.findall("atom:entry", ns):
            eid = (ent.findtext("atom:id", default="", namespaces=ns) or "").strip()
            title = WS_RE.sub(" ", (ent.findtext("atom:title", default="", namespaces=ns) or "")).strip()
            pub = (ent.findtext("atom:published", default="", namespaces=ns) or "").strip()
            summary = WS_RE.sub(" ", (ent.findtext("atom:summary", default="", namespaces=ns) or "")).strip()
            doi = (ent.findtext("arxiv:doi", default="", namespaces=ns) or "").strip()
            authors = [
                (au.findtext("atom:name", default="", namespaces=ns) or "").strip()
                for au in ent.findall("atom:author", ns)
                if (au.findtext("atom:name", default="", namespaces=ns) or "").strip()
            ]
            recs.append({
                "id": eid,
                "arxiv_id": eid,
                "doi": doi,
                "title": title,
                "year": pub[:4],
                "authors": authors,
                "abstract": summary,
                "journal": "arXiv",
                "publication_type": "preprint",
            })
        return "arxiv_local", qstr, recs
    return None


def normalize_authors(raw_val: Any) -> tuple[list[str], str]:
    if is_na_token(raw_val):
        return [], "missing_in_source"
    if isinstance(raw_val, list):
        out: list[str] = []
        for a in raw_val:
            if isinstance(a, dict):
                if isinstance(a.get("author"), dict) and a["author"].get("display_name"):
                    out.append(str(a["author"]["display_name"]).strip())
                else:
                    nm = str(a.get("name") or f"{a.get('family', '')}, {a.get('given', '')}".strip(", ")).strip()
                    if nm:
                        out.append(nm)
            elif str(a).strip():
                out.append(str(a).strip())
        return (out, "present") if out else ([], "unknown_unparsed")
    if isinstance(raw_val, str):
        parts = [x.strip() for x in re.split(r";|\band\b", raw_val) if x.strip()]
        return (parts, "present") if parts else ([], "unknown_unparsed")
    return [], "unknown_unparsed"


def extract_relation_links(raw: dict[str, Any]) -> list[dict[str, str]]:
    links: list[dict[str, str]] = []
    # Crossref update-to
    upd_to = raw.get("update-to")
    if isinstance(upd_to, list):
        for item in upd_to:
            if isinstance(item, dict):
                t_doi, _ = norm_doi(item.get("DOI") or item.get("doi"))
                if t_doi:
                    links.append({
                        "relation_type": str(item.get("type") or item.get("label") or "update_to").lower(),
                        "target_doi": t_doi,
                        "target_pmid": "",
                        "target_arxiv": "",
                        "ref_source": str(item.get("label") or ""),
                    })
    # Crossref relation
    rel = raw.get("relation")
    if isinstance(rel, dict):
        for rtype, entries in rel.items():
            if isinstance(entries, list):
                for ent in entries:
                    if isinstance(ent, dict):
                        val = str(ent.get("id") or "")
                        t_doi, _ = norm_doi(val)
                        t_arx, _, _ = norm_arxiv_id(val)
                        if t_doi or t_arx:
                            links.append({
                                "relation_type": rtype.lower(),
                                "target_doi": t_doi,
                                "target_pmid": "",
                                "target_arxiv": t_arx,
                                "ref_source": "",
                            })
    # PubMed CommentsCorrectionsList
    for cc in raw.get("comments_corrections") or []:
        if isinstance(cc, dict):
            rt = str(cc.get("ref_type") or "").strip()
            tp, _ = norm_pmid(cc.get("pmid"))
            if rt:
                links.append({
                    "relation_type": rt.lower(),
                    "target_doi": "",
                    "target_pmid": tp,
                    "target_arxiv": "",
                    "ref_source": str(cc.get("ref_source") or ""),
                })
    # Explicit preprint/published/erratum links
    for key, rtype in (("published_doi", "is-preprint-of"), ("preprint_doi", "has-preprint"), ("erratum_for_doi", "erratum_for")):
        if raw.get(key):
            t_doi, _ = norm_doi(raw.get(key))
            if t_doi:
                links.append({"relation_type": rtype, "target_doi": t_doi, "target_pmid": "", "target_arxiv": "", "ref_source": ""})
    if raw.get("preprint_arxiv_id"):
        t_arx, _, _ = norm_arxiv_id(raw.get("preprint_arxiv_id"))
        if t_arx:
            links.append({"relation_type": "has-preprint", "target_doi": "", "target_pmid": "", "target_arxiv": t_arx, "ref_source": ""})
    return links


def normalize_source_record(raw: dict[str, Any], source_db: str, idx: int) -> dict[str, Any]:
    rid = str(raw.get("record_id") or raw.get("id") or raw.get("EID") or f"{source_db}-{idx:03d}")
    title_raw = (
        raw.get("title")
        or raw.get("paper_title")
        or raw.get("TI")
        or raw.get("display_name")
        or raw.get("Article Title")
        or raw.get("Document Title")
        or raw.get("篇名")
        or raw.get("题名")
        or raw.get("dc:title")
    )
    if isinstance(title_raw, list):
        title_raw = title_raw[0] if title_raw else ""
    title = "" if is_na_token(title_raw) else str(title_raw).strip()

    ploc = raw.get("primary_location") if isinstance(raw.get("primary_location"), dict) else {}
    psrc = ploc.get("source") if isinstance(ploc.get("source"), dict) else {}
    journal_raw = (
        raw.get("journal")
        or raw.get("container-title")
        or raw.get("journalTitle")
        or raw.get("venue")
        or raw.get("JO")
        or raw.get("Source title")
        or raw.get("publicationName")
        or raw.get("刊名")
        or raw.get("来源")
        or psrc.get("display_name")
    )
    if isinstance(journal_raw, list):
        journal_raw = journal_raw[0] if journal_raw else ""
    journal = "" if is_na_token(journal_raw) else str(journal_raw).strip()

    year_raw = (
        raw.get("year")
        or raw.get("pub_year")
        or raw.get("pubYear")
        or raw.get("published_year")
        or raw.get("PY")
        or raw.get("publication_year")
        or raw.get("published-print")
        or raw.get("published")
        or raw.get("年")
        or raw.get("发表时间")
    )
    year_val, year_status = parse_year(year_raw)
    authors_val, authors_status = normalize_authors(
        raw.get("authors")
        or raw.get("author")
        or raw.get("authorString")
        or raw.get("AU")
        or raw.get("authorships")
        or raw.get("Authors")
        or raw.get("作者")
    )

    ab_raw = raw.get("abstract") or raw.get("abstractText") or raw.get("AB") or raw.get("summary") or raw.get("摘要")
    if not ab_raw and raw.get("abstract_inverted_index"):
        ab_raw = reconstruct_inverted_abstract(raw.get("abstract_inverted_index"))
    abstract = "" if is_na_token(ab_raw) else str(ab_raw).strip()

    pt_raw = raw.get("publication_type") or raw.get("type") or raw.get("pubType") or raw.get("文献类型")
    pub_type = "" if is_na_token(pt_raw) else str(pt_raw).strip()

    ids_obj = raw.get("ids") if isinstance(raw.get("ids"), dict) else {}
    doi, doi_status = norm_doi(raw.get("doi") or raw.get("DOI") or raw.get("prism:doi") or ids_obj.get("doi"))
    pmid, pmid_status = norm_pmid(raw.get("pmid") or raw.get("PMID") or ids_obj.get("pmid"))
    pmcid, pmcid_status = norm_pmcid(raw.get("pmcid") or raw.get("PMCID") or ids_obj.get("pmcid"))
    arxiv_base, arxiv_raw_ver, arxiv_status = norm_arxiv_id(raw.get("arxiv_id") or raw.get("arxiv") or ids_obj.get("arxiv"))

    relation_links = extract_relation_links(raw)
    status_str = str(raw.get("status") or raw.get("publication_status") or "").lower()
    retracted = (
        bool(raw.get("retracted"))
        or bool(raw.get("is_retracted"))
        or ("retract" in status_str)
        or bool(RETRACTION_TITLE_RE.search(title))
        or any(lnk.get("relation_type") in ("retraction", "retractionof") for lnk in relation_links)
    )
    correction_or_erratum = (
        bool(raw.get("is_erratum"))
        or bool(ERRATUM_RE.search(pub_type))
        or bool(ERRATUM_RE.search(status_str))
        or bool(re.match(r"^(?:erratum|corrigendum|correction)\b[:\s]", title, re.I))
        or any(lnk.get("relation_type") in ("erratum", "correction", "erratum_for", "erratumfor") for lnk in relation_links)
    )

    venue_low = journal.lower()
    is_preprint_source = (
        bool(arxiv_base)
        or "preprint" in pub_type.lower()
        or "posted-content" in pub_type.lower()
        or any(pv in venue_low for pv in PREPRINT_VENUES)
        or base_db_name(source_db) == "arxiv"
    )
    if retracted:
        pub_stage = "retracted"
    elif correction_or_erratum:
        pub_stage = "erratum"
    elif is_preprint_source:
        pub_stage = "preprint"
    elif "aheadofprint" in status_str or "online_first" in status_str or "early_access" in pub_type.lower():
        pub_stage = "online_first"
    elif journal or doi:
        pub_stage = "published"
    else:
        pub_stage = "unknown"

    field_status = {
        "doi": doi_status,
        "pmid": pmid_status,
        "pmcid": pmcid_status,
        "arxiv_id": arxiv_status,
        "title": "present" if title else "missing_in_source",
        "authors": authors_status,
        "journal": "present" if journal else "missing_in_source",
        "year": year_status,
        "publication_type": "present" if pub_type else "missing_in_source",
        "abstract": "present" if abstract else "missing_in_source",
    }
    return {
        "raw_record_id": rid,
        "source_db": source_db,
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "arxiv_id": arxiv_base,
        "arxiv_raw_id": arxiv_raw_ver,
        "title": title,
        "norm_title": norm_title(title),
        "authors": authors_val,
        "first_author_surname": first_author_surname(authors_val),
        "journal": journal,
        "year": year_val,
        "publication_type": pub_type,
        "publication_stage": pub_stage,
        "abstract": abstract,
        "retracted_flag": retracted,
        "correction_or_erratum_flag": correction_or_erratum,
        "relation_links": relation_links,
        "field_status": field_status,
    }


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    files_inventory: list[dict[str, Any]] = []
    source_batches: list[dict[str, Any]] = []
    import_states: list[dict[str, Any]] = []
    pdf_previews: list[dict[str, Any]] = []
    ref_graph = case_data.get("reference_graph") if isinstance(case_data.get("reference_graph"), dict) else {}

    for key in ("database_responses", "sources", "source_results"):
        if isinstance(case_data.get(key), list):
            source_batches.extend(x for x in case_data[key] if isinstance(x, dict))
    for key in ("incremental_import_states", "import_states"):
        if isinstance(case_data.get(key), list):
            import_states.extend(x for x in case_data[key] if isinstance(x, dict))

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size, "ext": p.suffix.lower()})
        if rel in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError as exc:
                source_batches.append({"source_db": p.stem or rel, "query_string": "", "degradation_status": "schema_changed", "records": [], "parse_error": str(exc)})
                continue
            if isinstance(obj, dict):
                if "reference_graph" in p.name.lower() or "retained_edges" in obj:
                    ref_graph = obj
                elif "import" in p.name.lower() or "incremental_import_state" in obj:
                    import_states.append({"source_db": obj.get("source_db") or "organizer_local_import", "records": obj.get("records") or obj.get("results") or []})
                elif isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
                    q_meta = obj["message"].get("query", {})
                    q_str = q_meta.get("search-terms") or q_meta.get("query.bibliographic") or ""
                    source_batches.append({"source_db": "crossref_local", "query_string": q_str, "degradation_status": obj.get("degradation_status") or "offline_snapshot_only", "records": obj["message"]["items"]})
                elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
                    source_batches.append({"source_db": "europepmc_local", "query_string": obj.get("request", {}).get("queryString", ""), "degradation_status": obj.get("degradation_status") or "offline_snapshot_only", "records": obj["resultList"]["result"]})
                elif isinstance(obj.get("records"), list) or isinstance(obj.get("results"), list):
                    sdb = obj.get("source_db") or ("openalex_local" if "openalex" in p.stem.lower() else p.stem)
                    source_batches.append({"source_db": sdb, "query_string": obj.get("query_string") or "", "degradation_status": obj.get("degradation_status") or "offline_snapshot_only", "records": obj.get("records") or obj.get("results") or []})
        elif ext in (".jsonl", ".ndjson"):
            recs = []
            for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.strip():
                    try:
                        recs.append(json.loads(ln))
                    except json.JSONDecodeError:
                        pass
            source_batches.append({"source_db": p.stem, "query_string": "", "degradation_status": "offline_snapshot_only", "records": recs})
        elif ext == ".xml":
            parsed = parse_xml_records(p)
            if parsed is not None:
                sdb, qstr, recs = parsed
                source_batches.append({"source_db": sdb, "query_string": qstr, "degradation_status": "offline_snapshot_only", "records": recs})
            else:
                source_batches.append({"source_db": p.stem or rel, "query_string": "", "degradation_status": "schema_changed", "records": []})
        elif ext in (".csv", ".tsv"):
            source_batches.append({"source_db": p.stem or "csv_export", "query_string": "", "degradation_status": "offline_snapshot_only", "records": load_tabular(p)})
        elif ext == ".ris":
            source_batches.append({"source_db": p.stem or "ris_export", "query_string": "", "degradation_status": "offline_snapshot_only", "records": parse_ris_records(p)})
        elif ext == ".bib":
            source_batches.append({"source_db": p.stem or "bibtex_export", "query_string": "", "degradation_status": "offline_snapshot_only", "records": parse_bib_records(p)})
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_preview(p))

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "query_plan": case_data.get("query_plan") if isinstance(case_data.get("query_plan"), dict) else {},
        "reference_graph": ref_graph,
        "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory,
        "source_batches": source_batches,
        "import_states": import_states,
        "pdf_previews": pdf_previews,
    }


def _translate_single_db(base_db: str, concepts: list[str], y0: int | None, y1: int | None) -> tuple[str, list[str], str]:
    term_expr = " AND ".join(f'"{c}"' if " " in c else c for c in concepts)
    encoded_terms = urllib.parse.quote_plus(" ".join(concepts))
    has_yr = y0 is not None and y1 is not None

    if base_db == "pubmed":
        clauses = [f'("{c}"[tiab] OR "{c}"[mh])' if " " in c else f"({c}[tiab] OR {c}[mh])" for c in concepts]
        q = " AND ".join(clauses) + (f" AND {y0}:{y1}[dp]" if has_yr else "")
        return q, ["[tiab]", "[mh]", "[dp]", "[pt]"], "esearch_retstart_retmax"
    if base_db == "europepmc":
        q = " AND ".join(f'TITLE_ABS:"{c}"' for c in concepts) + (f" AND PUB_YEAR:[{y0} TO {y1}]" if has_yr else "")
        return q, ["TITLE_ABS", "PUB_YEAR", "SRC", "FIRST_PDATE"], "cursorMark"
    if base_db == "crossref":
        q = f"query.bibliographic={encoded_terms}" + (f"&filter=from-pub-date:{y0}-01-01,until-pub-date:{y1}-12-31" if has_yr else "")
        return q, ["query.bibliographic", "filter:from-pub-date", "filter:until-pub-date", "filter:type"], "deep_paging_cursor"
    if base_db == "openalex":
        oa_terms = urllib.parse.quote_plus(" AND ".join(f'"{c}"' if " " in c else c for c in concepts))
        if has_yr:
            q = f"filter=title_and_abstract.search:{oa_terms},publication_year:{y0}-{y1}"
        else:
            q = f"filter=title_and_abstract.search:{oa_terms}"
        return q, ["title_and_abstract.search", "publication_year", "is_retracted", "primary_location.source.id"], "cursor_paging"
    if base_db == "arxiv":
        q = " AND ".join(f'(ti:"{c}" OR abs:"{c}")' for c in concepts)
        if has_yr:
            q += f" AND submittedDate:[{y0}01010000 TO {y1}12312359]"
        return q, ["ti", "abs", "au", "cat", "submittedDate"], "start_max_results"
    if base_db == "scopus":
        q = f"TITLE-ABS-KEY({term_expr})" + (f" AND PUBYEAR > {y0 - 1} AND PUBYEAR < {y1 + 1}" if has_yr else "")
        return q, ["TITLE-ABS-KEY", "PUBYEAR", "DOCTYPE", "LANGUAGE"], "cursor_or_start_count"
    if base_db == "cnki":
        q = " AND ".join(f"(TI='{c}' OR AB='{c}')" for c in concepts) + (f" AND YE='{y0}-{y1}'" if has_yr else "")
        return q, ["TI", "AB", "KY", "YE", "AU"], "page_offset"
    if base_db == "embase":
        q = " AND ".join(f"('{c}':ti,ab,kw)" for c in concepts) + (f" AND [{y0}-{y1}]/py" if has_yr else "")
        return q, [":ti,ab,kw", "/py", "/de"], "session_paging"
    return term_expr, ["default_text"], "offset_limit"


def build_query_adaptations(
    query_plan: dict[str, Any],
    source_execution_log: list[dict[str, Any]],
) -> tuple[dict[str, str], list[dict[str, Any]], list[dict[str, Any]]]:
    concepts = [str(c) for c in query_plan.get("concepts", []) if str(c).strip()]
    yr = query_plan.get("year_range") or []
    y0, y1 = (int(yr[0]), int(yr[1])) if isinstance(yr, list) and len(yr) == 2 else (None, None)

    adaptations: dict[str, str] = {}
    matrix: list[dict[str, Any]] = []
    target_dbs = [str(d) for d in query_plan.get("target_databases", [])]
    observed_queries = {
        s["source_db"]: s.get("query_string", "")
        for s in source_execution_log
        if not s.get("is_incremental_import")
    }
    all_dbs = list(dict.fromkeys(target_dbs + list(observed_queries.keys())))

    for db in all_dbs:
        b = base_db_name(db)
        if not concepts:
            continue
        q, fields_sup, paging = _translate_single_db(b, concepts, y0, y1)
        adaptations[db] = q
        obs = observed_queries.get(db, "")
        matrix.append({
            "source_db": db,
            "base_db": b,
            "native_query": q,
            "fields_supported": fields_sup,
            "year_filter_applied": bool(y0 and y1),
            "pagination_strategy": paging,
            "observed_query": obs,
        })

    drift_issues: list[dict[str, Any]] = []
    seen_dbs = set(observed_queries.keys())
    for req_db in target_dbs:
        if req_db not in seen_dbs:
            drift_issues.append({
                "issue_type": "missing_requested_database",
                "source_db": req_db,
                "description": f"Requested target database '{req_db}' was missing from local snapshots/responses.",
            })

    for s in source_execution_log:
        if s.get("is_incremental_import"):
            continue
        db = s["source_db"]
        b = base_db_name(db)
        qstr = s.get("query_string", "")
        if not qstr:
            continue
        qlow = qstr.lower()
        if b != "scopus" and "TITLE-ABS-KEY" in qstr:
            drift_issues.append({
                "issue_type": "query_drift",
                "source_db": db,
                "description": f"Database {db} used incompatible Scopus syntax 'TITLE-ABS-KEY' instead of native {b} syntax.",
                "manual_review_target": f"source:{db}",
            })
        elif b != "pubmed" and any(tag in qlow for tag in ("[tiab]", "[mh]", "[title/abstract]", "[mesh]", "[dp]")):
            drift_issues.append({
                "issue_type": "query_drift",
                "source_db": db,
                "description": f"Database {db} used incompatible PubMed field tag in query instead of native {b} syntax.",
                "manual_review_target": f"source:{db}",
            })
        elif b != "europepmc" and ("title_abs:" in qlow or "pub_year:" in qlow):
            drift_issues.append({
                "issue_type": "query_drift",
                "source_db": db,
                "description": f"Database {db} used incompatible EuropePMC field tag instead of native {b} syntax.",
                "manual_review_target": f"source:{db}",
            })
        elif b != "openalex" and "title_and_abstract.search" in qlow:
            drift_issues.append({
                "issue_type": "query_drift",
                "source_db": db,
                "description": f"Database {db} used incompatible OpenAlex filter field instead of native {b} syntax.",
                "manual_review_target": f"source:{db}",
            })
        elif b != "arxiv" and ("submitteddate:" in qlow or re.search(r'\bti:"', qlow)):
            drift_issues.append({
                "issue_type": "query_drift",
                "source_db": db,
                "description": f"Database {db} used incompatible arXiv query syntax instead of native {b} syntax.",
                "manual_review_target": f"source:{db}",
            })
        elif concepts:
            c_toks = [tok for c in concepts for tok in re.findall(r"[a-z0-9\u4e00-\u9fff]+", c.lower()) if len(tok) >= 2]
            if c_toks and not any(tok in qlow for tok in c_toks):
                drift_issues.append({
                    "issue_type": "query_drift",
                    "source_db": db,
                    "description": f"Database {db} query_string {qstr!r} omits all target concepts {concepts}.",
                    "manual_review_target": f"source:{db}",
                })

    return adaptations, matrix, drift_issues


def analyze(input_dir: Path, title_threshold: float = 0.86, id_collision_floor: float = 0.55) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    uncertainties: list[dict[str, Any]] = []
    source_execution_log: list[dict[str, Any]] = []
    all_records: list[dict[str, Any]] = []
    db_degradation: dict[str, str] = {}

    for b_idx, batch in enumerate(inv["source_batches"], start=1):
        sdb = str(batch.get("source_db") or f"source_{b_idx}")
        dstatus = str(batch.get("degradation_status") or "ok")
        recs = batch.get("records") or batch.get("results") or []
        db_degradation[sdb] = dstatus
        source_execution_log.append({
            "source_db": sdb,
            "query_string": str(batch.get("query_string") or ""),
            "degradation_status": dstatus,
            "raw_hit_count": len(recs),
            "is_incremental_import": False,
        })
        if dstatus in ("rate_limited", "unavailable", "schema_changed", "partial_timeout"):
            uncertainties.append({
                "issue_type": "source_degradation",
                "source_db": sdb,
                "description": f"Database {sdb} reported degradation_status={dstatus}; coverage from this source is incomplete.",
                "manual_review_target": f"source:{sdb}",
            })
        for r_idx, raw in enumerate(recs, start=1):
            if isinstance(raw, dict):
                all_records.append(normalize_source_record(raw, sdb, r_idx))

    for imp_idx, imp in enumerate(inv["import_states"], start=1):
        sdb = str(imp.get("source_db") or f"organizer_local_import_{imp_idx}")
        recs = imp.get("records") or imp.get("results") or []
        db_degradation[sdb] = "offline_snapshot_only"
        source_execution_log.append({
            "source_db": sdb,
            "query_string": "[LOCAL_INCREMENTAL_IMPORT]",
            "degradation_status": "offline_snapshot_only",
            "raw_hit_count": len(recs),
            "is_incremental_import": True,
        })
        for r_idx, raw in enumerate(recs, start=1):
            if isinstance(raw, dict):
                all_records.append(normalize_source_record(raw, sdb, r_idx))

    query_adaptations, query_translation_matrix, drift_issues = build_query_adaptations(inv["query_plan"], source_execution_log)
    uncertainties.extend(drift_issues)

    merged_records: list[dict[str, Any]] = []
    field_conflicts: list[dict[str, Any]] = []
    seen_id: dict[tuple[str, str], dict[str, Any]] = {}
    id_origin_db: dict[tuple[str, str], str] = {}
    duplicates_merged = 0
    dedup_tiers = {
        "exact_doi": 0,
        "exact_pmid": 0,
        "exact_pmcid": 0,
        "exact_arxiv_id": 0,
        "fuzzy_title_author_year": 0,
        "transitive_hub_merges": 0,
    }
    raw_stage_map: dict[str, str] = {}

    for rec in all_records:
        raw_key = f"{rec['source_db']}:{rec['raw_record_id']}"
        raw_stage_map[raw_key] = rec["publication_stage"]

        target: dict[str, Any] | None = None
        match_basis = ""
        matched_tier = ""
        is_transitive = False
        for k in ("doi", "pmid", "pmcid", "arxiv_id"):
            val = rec.get(k, "")
            if val and (k, val) in seen_id:
                cand = seen_id[(k, val)]
                if rec["norm_title"] and cand["norm_title"] and title_jaccard(rec["norm_title"], cand["norm_title"]) < id_collision_floor:
                    uncertainties.append({
                        "issue_type": "identifier_conflict",
                        "record_id": rec["raw_record_id"],
                        "description": f"ID collision on {k}={val} between {rec['source_db']}:{rec['raw_record_id']} and {cand['canonical_id']}; kept separate.",
                        "manual_review_target": f"record:{rec['raw_record_id']}",
                    })
                else:
                    target = cand
                    matched_tier = f"exact_{k}"
                    match_basis = f"{matched_tier}:{val}"
                    if id_origin_db.get((k, val)) != cand["source_dbs"][0]:
                        is_transitive = True
                break

        if not target and rec["norm_title"]:
            for cand in merged_records:
                # Never fuzzy-merge an erratum/correction notice into an original paper
                if rec["correction_or_erratum_flag"] != cand.get("correction_or_erratum_flag", False):
                    continue
                sim = title_jaccard(rec["norm_title"], cand["norm_title"])
                if sim >= title_threshold:
                    a_ok = not rec["first_author_surname"] or not cand["first_author_surname"] or rec["first_author_surname"] == cand["first_author_surname"]
                    y_ok = rec["year"] is None or cand["year"] is None or abs(rec["year"] - cand["year"]) <= 1
                    if a_ok and y_ok:
                        target = cand
                        matched_tier = "fuzzy_title_author_year"
                        match_basis = f"{matched_tier}:sim={sim:.2f}"
                        break

        if target is None:
            cid = f"CAN-{len(merged_records) + 1:03d}"
            fp = {f: rec["source_db"] for f, st in rec["field_status"].items() if st == "present"}
            merged_obj = {
                "canonical_id": cid,
                "source_dbs": [rec["source_db"]],
                "raw_record_ids": [raw_key],
                "merge_bases": [],
                "doi": rec["doi"],
                "pmid": rec["pmid"],
                "pmcid": rec["pmcid"],
                "arxiv_id": rec["arxiv_id"],
                "title": rec["title"],
                "norm_title": rec["norm_title"],
                "authors": rec["authors"],
                "first_author_surname": rec["first_author_surname"],
                "journal": rec["journal"],
                "year": rec["year"],
                "publication_type": rec["publication_type"],
                "publication_stages": [rec["publication_stage"]],
                "abstract": rec["abstract"],
                "retracted_flag": rec["retracted_flag"],
                "correction_or_erratum_flag": rec["correction_or_erratum_flag"],
                "has_erratum_or_correction": rec["correction_or_erratum_flag"],
                "relation_links": list(rec["relation_links"]),
                "field_provenance": fp,
                "field_status": dict(rec["field_status"]),
            }
            merged_records.append(merged_obj)
            for k in ("doi", "pmid", "pmcid", "arxiv_id"):
                if rec.get(k):
                    seen_id[(k, rec[k])] = merged_obj
                    id_origin_db[(k, rec[k])] = rec["source_db"]
        else:
            duplicates_merged += 1
            if matched_tier in dedup_tiers:
                dedup_tiers[matched_tier] += 1
            if is_transitive:
                dedup_tiers["transitive_hub_merges"] += 1
            if rec["source_db"] not in target["source_dbs"]:
                target["source_dbs"].append(rec["source_db"])
            target["raw_record_ids"].append(raw_key)
            target["merge_bases"].append(match_basis)
            if rec["publication_stage"] not in target["publication_stages"]:
                target["publication_stages"].append(rec["publication_stage"])
            if rec["retracted_flag"]:
                target["retracted_flag"] = True
            if rec["correction_or_erratum_flag"]:
                target["correction_or_erratum_flag"] = True
                target["has_erratum_or_correction"] = True
            for lnk in rec["relation_links"]:
                if lnk not in target["relation_links"]:
                    target["relation_links"].append(lnk)

            for k in ("doi", "pmid", "pmcid", "arxiv_id"):
                if rec.get(k) and (k, rec[k]) not in seen_id:
                    seen_id[(k, rec[k])] = target
                    id_origin_db[(k, rec[k])] = rec["source_db"]

            if rec["authors"] and not target["authors"]:
                target["authors"] = rec["authors"]
                target["first_author_surname"] = rec["first_author_surname"]
                target["field_provenance"]["authors"] = rec["source_db"]
                target["field_status"]["authors"] = "present"
            elif (
                rec["authors"]
                and target["authors"]
                and rec["first_author_surname"]
                and target["first_author_surname"]
                and rec["first_author_surname"] != target["first_author_surname"]
            ):
                old_src = target["field_provenance"].get("authors", "unspecified")
                winner = rec["source_db"] if get_source_priority(rec["source_db"]) < get_source_priority(old_src) else old_src
                old_au = list(target["authors"])
                if winner == rec["source_db"]:
                    target["authors"] = rec["authors"]
                    target["first_author_surname"] = rec["first_author_surname"]
                    target["field_provenance"]["authors"] = rec["source_db"]
                k1 = f"{old_src}#1" if old_src == rec["source_db"] else old_src
                k2 = f"{rec['source_db']}#2" if old_src == rec["source_db"] else rec["source_db"]
                field_conflicts.append({
                    "canonical_id": target["canonical_id"],
                    "field": "authors",
                    "values": {k1: old_au, k2: rec["authors"]},
                    "winning_source": winner,
                })
                uncertainties.append({
                    "issue_type": "cross_db_field_conflict",
                    "canonical_id": target["canonical_id"],
                    "description": f"First author surname differs between {old_src} and {rec['source_db']}; kept {winner}.",
                    "manual_review_target": f"record:{target['canonical_id']}:authors",
                })

            for f in ("title", "journal", "year", "publication_type", "abstract", "doi", "pmid", "pmcid", "arxiv_id"):
                new_val = rec.get(f)
                old_val = target.get(f)
                if new_val and not old_val:
                    target[f] = new_val
                    target["field_provenance"][f] = rec["source_db"]
                    target["field_status"][f] = "present"
                elif new_val and old_val and str(new_val).strip().lower() != str(old_val).strip().lower():
                    old_src = target["field_provenance"].get(f, "unspecified")
                    new_prio = get_source_priority(rec["source_db"])
                    old_prio = get_source_priority(old_src)
                    winner = rec["source_db"] if new_prio < old_prio else old_src
                    if winner == rec["source_db"]:
                        target[f] = new_val
                        target["field_provenance"][f] = rec["source_db"]
                    k1 = f"{old_src}#1" if old_src == rec["source_db"] else old_src
                    k2 = f"{rec['source_db']}#2" if old_src == rec["source_db"] else rec["source_db"]
                    field_conflicts.append({
                        "canonical_id": target["canonical_id"],
                        "field": f,
                        "values": {k1: old_val, k2: new_val},
                        "winning_source": winner,
                    })
                    uncertainties.append({
                        "issue_type": "cross_db_field_conflict",
                        "canonical_id": target["canonical_id"],
                        "description": f"Field '{f}' differs between {old_src} ({old_val}) and {rec['source_db']} ({new_val}); kept {winner}.",
                        "manual_review_target": f"record:{target['canonical_id']}:{f}",
                    })

            for f, st in rec["field_status"].items():
                if st == "unknown_unparsed" and target["field_status"].get(f) == "missing_in_source":
                    target["field_status"][f] = "unknown_unparsed"

    # Build preprint_published_linkage & erratum_correction_links
    doi_to_can = {m["doi"]: m for m in merged_records if m.get("doi")}
    pmid_to_can = {m["pmid"]: m for m in merged_records if m.get("pmid")}
    arxiv_to_can = {m["arxiv_id"]: m for m in merged_records if m.get("arxiv_id")}

    preprint_published_linkage: list[dict[str, Any]] = []
    erratum_correction_links: list[dict[str, Any]] = []
    seen_ppl_keys: set[tuple[str, str]] = set()
    seen_ecl_keys: set[tuple[str, str, str]] = set()

    for m in merged_records:
        # Case 1: merged record itself spans both preprint and published stages
        stages = set(m.get("publication_stages", []))
        if "preprint" in stages and ("published" in stages or "online_first" in stages):
            pre_srcs = [rid.split(":", 1)[0] for rid in m["raw_record_ids"] if raw_stage_map.get(rid) == "preprint"]
            pub_srcs = [rid.split(":", 1)[0] for rid in m["raw_record_ids"] if raw_stage_map.get(rid) in ("published", "online_first")]
            key = (m["canonical_id"], m["canonical_id"])
            if key not in seen_ppl_keys:
                seen_ppl_keys.add(key)
                preprint_published_linkage.append({
                    "linkage_id": f"PPL-{len(preprint_published_linkage) + 1:03d}",
                    "linkage_type": "merged_preprint_published_pair",
                    "preprint_canonical_id": m["canonical_id"],
                    "published_canonical_id": m["canonical_id"],
                    "preprint_arxiv_id": m.get("arxiv_id", ""),
                    "published_doi": m.get("doi", ""),
                    "preprint_sources": pre_srcs,
                    "published_sources": pub_srcs,
                })

        # Case 2: explicit relation links (preprint <-> published, erratum/retraction -> target)
        for lnk in m.get("relation_links", []):
            rtype = lnk.get("relation_type", "")
            t_doi = lnk.get("target_doi", "")
            t_pmid = lnk.get("target_pmid", "")
            t_arx = lnk.get("target_arxiv", "")
            target_can = doi_to_can.get(t_doi) or pmid_to_can.get(t_pmid) or arxiv_to_can.get(t_arx)
            if rtype in ("is-preprint-of", "has-preprint", "preprint_of", "published_version"):
                t_cid = target_can["canonical_id"] if target_can else (t_doi or t_arx)
                pair_key = (min(m["canonical_id"], t_cid), max(m["canonical_id"], t_cid))
                if pair_key not in seen_ppl_keys:
                    seen_ppl_keys.add(pair_key)
                    is_m_pre = "preprint" in stages
                    preprint_published_linkage.append({
                        "linkage_id": f"PPL-{len(preprint_published_linkage) + 1:03d}",
                        "linkage_type": "linked_preprint_published_relation",
                        "preprint_canonical_id": m["canonical_id"] if is_m_pre else t_cid,
                        "published_canonical_id": t_cid if is_m_pre else m["canonical_id"],
                        "preprint_arxiv_id": m.get("arxiv_id") or t_arx,
                        "published_doi": (target_can.get("doi") if target_can and is_m_pre else m.get("doi")) or t_doi,
                        "preprint_sources": m["source_dbs"] if is_m_pre else (target_can["source_dbs"] if target_can else []),
                        "published_sources": (target_can["source_dbs"] if target_can and is_m_pre else m["source_dbs"]),
                    })
            elif rtype in ("erratum", "correction", "erratum_for", "erratumin", "erratumfor", "retractionin", "retractionof", "retraction", "expression_of_concern", "update_to"):
                t_cid = target_can["canonical_id"] if target_can else ""
                ekey = (m["canonical_id"], t_cid or t_doi or t_pmid, rtype)
                if ekey not in seen_ecl_keys:
                    seen_ecl_keys.add(ekey)
                    erratum_correction_links.append({
                        "link_id": f"ECL-{len(erratum_correction_links) + 1:03d}",
                        "link_type": rtype,
                        "source_canonical_id": m["canonical_id"],
                        "target_canonical_id": t_cid,
                        "target_doi": t_doi,
                        "target_pmid": t_pmid,
                        "ref_source": lnk.get("ref_source", ""),
                    })
                # PubMed RetractionIn / ErratumIn on record m means m itself is retracted/corrected by target notice;
                # RetractionOf / ErratumFor / Crossref update-to on notice m means target_can is retracted/corrected.
                if rtype == "retractionin":
                    m["retracted_flag"] = True
                elif rtype == "erratumin":
                    m["has_erratum_or_correction"] = True
                elif target_can is not None:
                    target_can["has_erratum_or_correction"] = True
                    if "retract" in rtype:
                        target_can["retracted_flag"] = True

    # Per-DB coverage + missing field rates
    db_missing_counts: dict[str, dict[str, int]] = {}
    db_rec_totals: dict[str, int] = {}
    for rec in all_records:
        sdb = rec["source_db"]
        db_rec_totals[sdb] = db_rec_totals.get(sdb, 0) + 1
        mc = db_missing_counts.setdefault(sdb, {f: 0 for f in CORE_PROFILE_FIELDS})
        for f in CORE_PROFILE_FIELDS:
            if rec["field_status"].get(f) != "present":
                mc[f] += 1

    db_stats: dict[str, dict[str, Any]] = {}
    for entry in source_execution_log:
        sdb = entry["source_db"]
        tot = db_rec_totals.get(sdb, 0)
        mc = db_missing_counts.get(sdb, {f: 0 for f in CORE_PROFILE_FIELDS})
        rates = {f: round(mc[f] / tot, 3) if tot > 0 else 1.0 for f in CORE_PROFILE_FIELDS}
        db_stats.setdefault(sdb, {
            "raw_hits": 0,
            "unique_only_hits": 0,
            "shared_hits": 0,
            "degradation_status": db_degradation.get(sdb, "offline_snapshot_only"),
            "missing_field_rates": rates,
        })
        db_stats[sdb]["raw_hits"] += entry["raw_hit_count"]

    single_db_only_count = 0
    cjk_record_count = 0
    preprint_count = 0
    published_count = 0
    for m in merged_records:
        m.pop("norm_title", None)
        m.pop("first_author_surname", None)
        if CJK_RE.search(m.get("title", "")):
            cjk_record_count += 1
        stages = m.get("publication_stages", [])
        if "preprint" in stages and "published" not in stages:
            preprint_count += 1
        if "published" in stages or "online_first" in stages:
            published_count += 1
        if len(m["source_dbs"]) == 1:
            single_db_only_count += 1
            sdb = m["source_dbs"][0]
            db_stats[sdb]["unique_only_hits"] += 1
        else:
            for sdb in m["source_dbs"]:
                db_stats[sdb]["shared_hits"] += 1

    source_coverage_summary = [{"source_db": k, **v} for k, v in db_stats.items()]

    systematic_missing_by_db = {
        c["source_db"]: [f for f, r in c["missing_field_rates"].items() if r >= 0.5]
        for c in source_coverage_summary
        if c["raw_hits"] > 0 and any(r >= 0.5 for r in c["missing_field_rates"].values())
    }
    database_bias_and_dedup_audit = {
        "total_sources_queried": sum(1 for s in source_execution_log if not s.get("is_incremental_import")),
        "incremental_import_sources_isolated": sum(1 for s in source_execution_log if s.get("is_incremental_import")),
        "sources_degraded_count": sum(1 for s in source_execution_log if s.get("degradation_status") in ("rate_limited", "unavailable", "schema_changed", "partial_timeout")),
        "query_drift_count": sum(1 for u in uncertainties if u.get("issue_type") == "query_drift"),
        "dedup_tier_breakdown": dedup_tiers,
        "unique_contribution_by_db": {c["source_db"]: c["unique_only_hits"] for c in source_coverage_summary},
        "single_db_only_records": single_db_only_count,
        "single_db_blind_spot_ratio": round(single_db_only_count / max(len(merged_records), 1), 3),
        "preprint_count": preprint_count,
        "published_count": published_count,
        "preprint_share_ratio": round(preprint_count / max(len(merged_records), 1), 3),
        "cjk_record_count": cjk_record_count,
        "retracted_count": sum(1 for m in merged_records if m.get("retracted_flag")),
        "erratum_or_correction_count": sum(1 for m in merged_records if m.get("has_erratum_or_correction") or m.get("correction_or_erratum_flag")),
        "preprint_published_link_count": len(preprint_published_linkage),
        "erratum_correction_link_count": len(erratum_correction_links),
        "systematic_missing_fields_by_db": systematic_missing_by_db,
    }

    # Reference graph grounding if provided
    ref_graph_summary: dict[str, Any] = {}
    if inv["reference_graph"]:
        edges = inv["reference_graph"].get("retained_edges", [])
        merged_dois = {m["doi"] for m in merged_records if m.get("doi")}
        merged_arxivs = {m["arxiv_id"] for m in merged_records if m.get("arxiv_id")}
        resolved_edges = 0
        for e in edges if isinstance(edges, list) else []:
            if not isinstance(e, dict):
                continue
            to_doi = norm_doi(e.get("to_doi"))[0]
            to_arx = norm_arxiv_id(e.get("to_arxiv"))[0]
            if (to_doi and to_doi in merged_dois) or (to_arx and to_arx in merged_arxivs):
                resolved_edges += 1
        ref_graph_summary = {
            "seed_paper_doi": inv["reference_graph"].get("seed_paper_doi", ""),
            "retained_edge_count": len(edges) if isinstance(edges, list) else 0,
            "linked_in_merged_set": resolved_edges,
        }

    merge_summary = {
        "raw_total_records": len(all_records),
        "duplicates_merged_count": duplicates_merged,
        "merged_unique_records": len(merged_records),
        "retracted_count": database_bias_and_dedup_audit["retracted_count"],
        "erratum_or_correction_count": database_bias_and_dedup_audit["erratum_or_correction_count"],
    }

    blocking_types = {"source_degradation", "identifier_conflict", "query_drift", "missing_requested_database"}
    has_blocking = any(u.get("issue_type") in blocking_types for u in uncertainties)
    status = "partial" if has_blocking else "success"

    return {
        "case_id": inv["case_id"],
        "status": status,
        "output_contract": inv["output_contract"],
        "boundary_declaration": {
            "mode": "local_source_bound",
            "live_remote_coverage": "not_checked_offline",
            "global_novelty_claim": False,
        },
        "files_inventory": inv["files_inventory"],
        "pdf_previews": inv["pdf_previews"],
        "query_adaptations": query_adaptations,
        "query_translation_matrix": query_translation_matrix,
        "reference_graph": ref_graph_summary,
        "merge_summary": merge_summary,
        "source_execution_log": source_execution_log,
        "source_coverage_summary": source_coverage_summary,
        "database_bias_and_dedup_audit": database_bias_and_dedup_audit,
        "preprint_published_linkage": preprint_published_linkage,
        "erratum_correction_links": erratum_correction_links,
        "merged_records": merged_records,
        "field_conflicts": field_conflicts,
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    ms = report["merge_summary"]
    audit = report.get("database_bias_and_dedup_audit", {})
    lines = [
        f"# Multi-Database Federated Merge (`{report['case_id']}`)",
        "",
        f"- Raw records: **{ms['raw_total_records']}** | Merged duplicates: **{ms['duplicates_merged_count']}** | Unique: **{ms['merged_unique_records']}**",
        f"- Conflicts: **{len(report['field_conflicts'])}** | Retracted: **{ms.get('retracted_count', 0)}** | Errata/Corrections: **{ms.get('erratum_or_correction_count', 0)}**",
        f"- Single-DB Blind Spot Ratio: **{audit.get('single_db_blind_spot_ratio', 0.0)}** | Preprint-Published Links: **{audit.get('preprint_published_link_count', 0)}**",
        "",
        "## Source Coverage Summary",
        "| Source DB | Raw Hits | Unique-Only Hits | Shared Hits | Status |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for s in report["source_coverage_summary"]:
        lines.append(f"| {s['source_db']} | {s['raw_hits']} | {s['unique_only_hits']} | {s['shared_hits']} | {s.get('degradation_status', '')} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize, deduplicate, and merge multi-database search payloads.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    parser.add_argument("--title-threshold", type=float, default=0.86)
    args = parser.parse_args()

    res = analyze(Path(args.input_dir), title_threshold=args.title_threshold)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md_out).write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "merge_summary": res["merge_summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
