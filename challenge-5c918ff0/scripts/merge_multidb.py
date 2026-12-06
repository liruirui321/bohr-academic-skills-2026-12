#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) multi-database search normalizer,
cross-DB query syntax adapter/auditor, transitive deduplicator, conflict logger,
and provenance merger for challenge-5c918ff0.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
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
    for b in ("publisher", "crossref", "europepmc", "pubmed", "openalex", "scopus", "arxiv", "cnki"):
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
            recs.append({
                "id": pmid or f"PM-{len(recs) + 1}",
                "pmid": pmid,
                "doi": doi,
                "title": title,
                "journal": journal,
                "year": year,
                "authors": authors,
                "abstract": ab,
                "publication_type": "; ".join(ptypes) if ptypes else "",
                "retracted": any("retract" in p.lower() for p in ptypes) or ("retract" in pub_status.lower()),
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
                # OpenAlex authorship format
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

    retracted = (
        bool(raw.get("retracted"))
        or bool(raw.get("is_retracted"))
        or ("retract" in str(raw.get("status") or "").lower())
        or bool(re.search(r"^\[?(?:retracted|withdrawn)\b", title, re.I))
    )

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
        "abstract": abstract,
        "retracted_flag": retracted,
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
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                if "reference_graph" in p.name.lower() or "retained_edges" in obj:
                    ref_graph = obj
                elif "import" in p.name.lower() or "incremental_import_state" in obj:
                    import_states.append({"source_db": obj.get("source_db") or "organizer_local_import", "records": obj.get("records") or obj.get("results") or []})
                elif isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
                    source_batches.append({"source_db": "crossref_local", "query_string": obj["message"].get("query", {}).get("search-terms", ""), "degradation_status": "offline_snapshot_only", "records": obj["message"]["items"]})
                elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
                    source_batches.append({"source_db": "europepmc_local", "query_string": obj.get("request", {}).get("queryString", ""), "degradation_status": "offline_snapshot_only", "records": obj["resultList"]["result"]})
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
        elif ext in (".csv", ".tsv"):
            source_batches.append({"source_db": p.stem or "csv_export", "query_string": "", "degradation_status": "offline_snapshot_only", "records": load_tabular(p)})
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


def build_query_adaptations(
    query_plan: dict[str, Any],
    source_execution_log: list[dict[str, Any]],
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    concepts = [str(c) for c in query_plan.get("concepts", []) if str(c).strip()]
    yr = query_plan.get("year_range") or []
    y0, y1 = (int(yr[0]), int(yr[1])) if isinstance(yr, list) and len(yr) == 2 else (None, None)
    term_expr = " AND ".join(f'"{c}"' if " " in c else c for c in concepts) if concepts else ""

    adaptations: dict[str, str] = {}
    target_dbs = [str(d) for d in query_plan.get("target_databases", [])]
    all_dbs = list(dict.fromkeys(target_dbs + [s["source_db"] for s in source_execution_log if not s.get("is_incremental_import")]))
    for db in all_dbs:
        b = base_db_name(db)
        if not term_expr:
            continue
        if b == "pubmed":
            q = " AND ".join(f"{c}[tiab]" for c in concepts) + (f" AND {y0}:{y1}[dp]" if y0 and y1 else "")
        elif b == "europepmc":
            q = " AND ".join(f'TITLE_ABS:"{c}"' for c in concepts) + (f" AND PUB_YEAR:[{y0} TO {y1}]" if y0 and y1 else "")
        elif b == "crossref":
            q = f"query.bibliographic={'+'.join(concepts)}" + (f"&filter=from-pub-date:{y0},until-pub-date:{y1}" if y0 and y1 else "")
        elif b == "openalex":
            q = f"search={'+'.join(concepts)}" + (f"&filter=publication_year:{y0}-{y1}" if y0 and y1 else "")
        elif b == "arxiv":
            q = " AND ".join(f'(ti:"{c}" OR abs:"{c}")' for c in concepts)
        elif b == "scopus":
            q = f"TITLE-ABS-KEY({term_expr})" + (f" AND PUBYEAR > {y0 - 1} AND PUBYEAR < {y1 + 1}" if y0 and y1 else "")
        elif b == "cnki":
            q = " AND ".join(f"(TI='{c}' OR AB='{c}')" for c in concepts) + (f" AND YE='{y0}-{y1}'" if y0 and y1 else "")
        else:
            q = term_expr
        adaptations[db] = q

    drift_issues: list[dict[str, Any]] = []
    seen_dbs = {s["source_db"] for s in source_execution_log if not s.get("is_incremental_import")}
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
        if b != "scopus" and "TITLE-ABS-KEY" in qstr:
            drift_issues.append({
                "issue_type": "query_drift",
                "source_db": db,
                "description": f"Database {db} used incompatible Scopus syntax 'TITLE-ABS-KEY' instead of native {b} syntax.",
                "manual_review_target": f"source:{db}",
            })
        elif b != "pubmed" and any(tag in qstr.lower() for tag in ("[tiab]", "[mh]", "[title/abstract]", "[mesh]")):
            drift_issues.append({
                "issue_type": "query_drift",
                "source_db": db,
                "description": f"Database {db} used incompatible PubMed field tag in query instead of native {b} syntax.",
                "manual_review_target": f"source:{db}",
            })
        elif concepts:
            q_low = qstr.lower()
            c_toks = [tok for c in concepts for tok in re.findall(r"[a-z0-9\u4e00-\u9fff]+", c.lower()) if len(tok) >= 2]
            if c_toks and not any(tok in q_low for tok in c_toks):
                drift_issues.append({
                    "issue_type": "query_drift",
                    "source_db": db,
                    "description": f"Database {db} query_string {qstr!r} omits all target concepts {concepts}.",
                    "manual_review_target": f"source:{db}",
                })

    return adaptations, drift_issues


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

    query_adaptations, drift_issues = build_query_adaptations(inv["query_plan"], source_execution_log)
    uncertainties.extend(drift_issues)

    merged_records: list[dict[str, Any]] = []
    field_conflicts: list[dict[str, Any]] = []
    seen_id: dict[tuple[str, str], dict[str, Any]] = {}
    duplicates_merged = 0

    for rec in all_records:
        target: dict[str, Any] | None = None
        match_basis = ""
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
                    match_basis = f"exact_{k}:{val}"
                break

        if not target and rec["norm_title"]:
            for cand in merged_records:
                sim = title_jaccard(rec["norm_title"], cand["norm_title"])
                if sim >= title_threshold:
                    a_ok = not rec["first_author_surname"] or not cand["first_author_surname"] or rec["first_author_surname"] == cand["first_author_surname"]
                    y_ok = rec["year"] is None or cand["year"] is None or abs(rec["year"] - cand["year"]) <= 1
                    if a_ok and y_ok:
                        target = cand
                        match_basis = f"fuzzy_title_author_year:sim={sim:.2f}"
                        break

        if target is None:
            cid = f"CAN-{len(merged_records) + 1:03d}"
            fp = {f: rec["source_db"] for f, st in rec["field_status"].items() if st == "present"}
            merged_obj = {
                "canonical_id": cid,
                "source_dbs": [rec["source_db"]],
                "raw_record_ids": [f"{rec['source_db']}:{rec['raw_record_id']}"],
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
                "abstract": rec["abstract"],
                "retracted_flag": rec["retracted_flag"],
                "field_provenance": fp,
                "field_status": dict(rec["field_status"]),
            }
            merged_records.append(merged_obj)
            for k in ("doi", "pmid", "pmcid", "arxiv_id"):
                if rec.get(k):
                    seen_id[(k, rec[k])] = merged_obj
        else:
            duplicates_merged += 1
            if rec["source_db"] not in target["source_dbs"]:
                target["source_dbs"].append(rec["source_db"])
            target["raw_record_ids"].append(f"{rec['source_db']}:{rec['raw_record_id']}")
            target["merge_bases"].append(match_basis)
            if rec["retracted_flag"]:
                target["retracted_flag"] = True

            # Register any newly brought IDs for transitive multi-hop merging
            for k in ("doi", "pmid", "pmcid", "arxiv_id"):
                if rec.get(k) and (k, rec[k]) not in seen_id:
                    seen_id[(k, rec[k])] = target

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

            # Preserve unknown_unparsed when target had missing_in_source
            for f, st in rec["field_status"].items():
                if st == "unknown_unparsed" and target["field_status"].get(f) == "missing_in_source":
                    target["field_status"][f] = "unknown_unparsed"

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

    for m in merged_records:
        m.pop("norm_title", None)
        m.pop("first_author_surname", None)
        if len(m["source_dbs"]) == 1:
            sdb = m["source_dbs"][0]
            db_stats[sdb]["unique_only_hits"] += 1
        else:
            for sdb in m["source_dbs"]:
                db_stats[sdb]["shared_hits"] += 1

    source_coverage_summary = [{"source_db": k, **v} for k, v in db_stats.items()]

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
        "retracted_count": sum(1 for m in merged_records if m.get("retracted_flag")),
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
        "reference_graph": ref_graph_summary,
        "merge_summary": merge_summary,
        "source_execution_log": source_execution_log,
        "source_coverage_summary": source_coverage_summary,
        "merged_records": merged_records,
        "field_conflicts": field_conflicts,
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    ms = report["merge_summary"]
    lines = [
        f"# Multi-Database Federated Merge (`{report['case_id']}`)",
        "",
        f"- Raw records across sources: **{ms['raw_total_records']}** | Merged duplicates: **{ms['duplicates_merged_count']}** | Unique records: **{ms['merged_unique_records']}**",
        f"- Field conflicts detected: **{len(report['field_conflicts'])}** | Retracted flagged: **{ms.get('retracted_count', 0)}**",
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
