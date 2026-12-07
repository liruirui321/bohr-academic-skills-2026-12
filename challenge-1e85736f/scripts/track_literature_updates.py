#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) incremental literature discovery & tracking
analyzer for challenge-1e85736f.

Supports multi-format ingest (.json, .jsonl, .bib, .ris, .xml, .csv, .tsv, .pdf),
timezone-aware cutoff-window delta detection (new_since_last_run,
superseded_preprint, delayed_ingest_backfill, stale_unverified), fine-grained
publication stages (published, online_first, preprint, retracted, erratum),
false-freshness guards, keyword/citation velocity & venue freshness ranking, and
idempotent monitoring digests.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
ARXIV_PREFIX_RE = re.compile(r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:)", re.I)
ARXIV_VER_RE = re.compile(r"^(.+?)(v\d+)$", re.I)
NON_ALNUM_RE = re.compile(r"[^\w\s]+", re.UNICODE)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WS_RE = re.compile(r"\s+")
PREPRINT_VENUES = ("arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "research square", "preprints")
REISSUE_RE = re.compile(r"\b(?:reissued|republished|republication of|reprint of|facsimile edition)\b", re.I)
RETRACTION_ERRATUM_RE = re.compile(r"(?:retract|withdraw|errat|corrigend|expression of concern|correction to)", re.I)

STAGE_RANK = {
    "retracted": 5,
    "erratum": 4,
    "published": 3,
    "online_first": 2,
    "preprint": 1,
    "unknown": 0,
}

VENUE_FRESHNESS_WEIGHT = {
    "published": 1.0,
    "online_first": 0.9,
    "preprint": 0.7,
    "erratum": 0.5,
    "retracted": 0.0,
    "unknown": 0.5,
}


def tz_from_name(tz_name: str) -> dt.tzinfo:
    s = (tz_name or "UTC").strip()
    if s.upper() in ("UTC", "Z", "GMT"):
        return dt.timezone.utc
    m = re.match(r"^(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d{2}))?$", s, re.I)
    if m:
        sign = 1 if m.group(1) == "+" else -1
        hrs = int(m.group(2))
        mins = int(m.group(3) or 0)
        return dt.timezone(sign * dt.timedelta(hours=hrs, minutes=mins))
    try:
        return ZoneInfo(s)
    except ZoneInfoNotFoundError:
        return dt.timezone.utc


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    s = DOI_PREFIX_RE.sub("", str(val).strip())
    return s.lower().strip()


def norm_id(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val)).upper().strip()


def parse_arxiv(val: Any) -> tuple[str, str]:
    if not val:
        return "", ""
    s = ARXIV_PREFIX_RE.sub("", str(val).strip()).strip()
    s = re.sub(r"\.pdf$", "", s, flags=re.I)
    m = ARXIV_VER_RE.match(s)
    if m:
        return m.group(1).lower(), m.group(2).lower()
    return s.lower(), ""


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = str(val).lower().replace("_", " ")
    s = NON_ALNUM_RE.sub(" ", s)
    return WS_RE.sub(" ", s).strip()


def title_tokens(t: str) -> set[str]:
    nt = norm_title(t)
    if not nt:
        return set()
    toks = set(nt.split())
    if CJK_RE.search(nt):
        cjk = "".join(CJK_RE.findall(nt))
        for i in range(len(cjk)):
            toks.add(cjk[i])
            if i + 1 < len(cjk):
                toks.add(cjk[i:i + 2])
    return toks


def title_jaccard(t1: str, t2: str) -> float:
    s1 = title_tokens(t1)
    s2 = title_tokens(t2)
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def first_author_surname(authors: Any) -> str:
    if not authors:
        return ""
    if isinstance(authors, list) and authors:
        first = authors[0]
        if isinstance(first, dict):
            if isinstance(first.get("author"), dict) and first["author"].get("display_name"):
                name = str(first["author"]["display_name"])
            else:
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


def parse_date(val: Any, default_tz: dt.tzinfo = dt.timezone.utc) -> dt.date | None:
    if val is None:
        return None
    if isinstance(val, dict) and "date-parts" in val:
        parts = val.get("date-parts", [[]])[0]
        if parts:
            y = int(parts[0])
            m = int(parts[1]) if len(parts) > 1 else 1
            d = int(parts[2]) if len(parts) > 2 else 1
            try:
                return dt.date(y, m, d)
            except ValueError:
                return None
    s = str(val).strip()
    # Full ISO timestamp with optional timezone offset -> convert to UTC date
    m_ts = re.search(
        r"\b(\d{4})-(\d{1,2})-(\d{1,2})[T\s](\d{1,2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:?\d{2})?",
        s,
        re.I,
    )
    if m_ts:
        try:
            y, mo, d = int(m_ts.group(1)), int(m_ts.group(2)), int(m_ts.group(3))
            hr, mi, sec = int(m_ts.group(4)), int(m_ts.group(5)), int(m_ts.group(6) or 0)
            tz_str = m_ts.group(7)
            tz = tz_from_name(tz_str) if tz_str else default_tz
            dtobj = dt.datetime(y, mo, d, hr, mi, sec, tzinfo=tz).astimezone(dt.timezone.utc)
            return dtobj.date()
        except ValueError:
            return None
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m_ym = re.search(r"\b(\d{4})-(\d{1,2})\b", s)
    if m_ym:
        try:
            return dt.date(int(m_ym.group(1)), int(m_ym.group(2)), 1)
        except ValueError:
            return None
    m_y = re.search(r"\b(19\d{2}|20\d{2})\b", s)
    if m_y:
        return dt.date(int(m_y.group(1)), 1, 1)
    return None


def parse_year(val: Any) -> int | None:
    d = parse_date(val)
    return d.year if d else None


def reconstruct_inverted_abstract(inv_idx: Any) -> str:
    if not isinstance(inv_idx, dict) or not inv_idx:
        return ""
    pos_words: dict[int, str] = {}
    for word, positions in inv_idx.items():
        if isinstance(positions, list):
            for pos in positions:
                if isinstance(pos, int):
                    pos_words[pos] = str(word)
    return " ".join(pos_words[i] for i in sorted(pos_words)) if pos_words else ""


def extract_record(
    raw: dict[str, Any],
    idx: int,
    default_channel: str = "query_feed",
    default_tz: dt.tzinfo = dt.timezone.utc,
) -> dict[str, Any]:
    rid = str(
        raw.get("record_id")
        or raw.get("ref_id")
        or raw.get("id")
        or raw.get("uid")
        or raw.get("EID")
        or f"REC-{idx:03d}"
    )
    title_raw = raw.get("title") or raw.get("paper_title") or raw.get("display_name") or raw.get("TI") or raw.get("Article Title") or ""
    if isinstance(title_raw, list):
        title = str(title_raw[0]).strip() if title_raw else ""
    else:
        title = str(title_raw).strip()

    ab_raw = raw.get("abstract") or raw.get("abstractText") or raw.get("summary") or raw.get("AB") or ""
    if not ab_raw and raw.get("abstract_inverted_index"):
        ab_raw = reconstruct_inverted_abstract(raw.get("abstract_inverted_index"))
    abstract = str(ab_raw).strip()

    ids_obj = raw.get("ids") if isinstance(raw.get("ids"), dict) else {}
    doi = norm_doi(raw.get("doi") or raw.get("DOI") or raw.get("prism:doi") or ids_obj.get("doi"))
    pmid = norm_id(raw.get("pmid") or raw.get("PMID") or ids_obj.get("pmid"))
    pmcid = norm_id(raw.get("pmcid") or raw.get("PMCID") or ids_obj.get("pmcid"))
    arxiv_base, arxiv_ver = parse_arxiv(raw.get("arxiv_id") or raw.get("arxiv") or ids_obj.get("arxiv"))
    if not arxiv_ver and raw.get("version"):
        v = str(raw.get("version")).strip().lower()
        if v:
            arxiv_ver = v

    pub_date = parse_date(
        raw.get("published_date")
        or raw.get("pub_date")
        or raw.get("published-print")
        or raw.get("published-online")
        or raw.get("published")
        or raw.get("issued")
        or raw.get("firstPublicationDate")
        or raw.get("publication_date")
        or raw.get("publication_year")
        or raw.get("year"),
        default_tz=default_tz,
    )
    idx_date = parse_date(
        raw.get("indexed_date")
        or raw.get("created_date")
        or raw.get("deposited_date")
        or raw.get("firstIndexDate")
        or raw.get("dateOfCreation")
        or raw.get("created"),
        default_tz=default_tz,
    )
    year = pub_date.year if pub_date else parse_year(raw.get("year") or raw.get("publication_year"))
    surname = first_author_surname(raw.get("authors") or raw.get("author") or raw.get("authorString") or raw.get("authorships"))

    ploc = raw.get("primary_location") if isinstance(raw.get("primary_location"), dict) else {}
    psrc = ploc.get("source") if isinstance(ploc.get("source"), dict) else {}
    venue_raw = raw.get("journal") or raw.get("venue") or raw.get("container-title") or raw.get("journalTitle") or psrc.get("display_name") or ""
    if isinstance(venue_raw, list):
        venue = str(venue_raw[0]).strip() if venue_raw else ""
    else:
        venue = str(venue_raw).strip()

    pub_type = str(raw.get("publication_type") or raw.get("type") or raw.get("pubType") or "").strip()
    status_txt = str(raw.get("status") or raw.get("record_status") or raw.get("update_type") or raw.get("publication_status") or "").lower()

    retracted = (
        bool(raw.get("retracted"))
        or bool(raw.get("is_retracted"))
        or bool(RETRACTION_ERRATUM_RE.search(status_txt))
        or bool(RETRACTION_ERRATUM_RE.search(pub_type))
        or bool(re.match(r"^\[?(?:retracted|withdrawn|retraction|erratum|corrigendum|correction)\b", title, re.I))
    )
    is_erratum = (
        bool(raw.get("is_erratum"))
        or any(k in status_txt for k in ("errat", "corrigend", "correction"))
        or any(k in pub_type.lower() for k in ("errat", "corrigend", "correction"))
        or bool(re.match(r"^\[?(?:erratum|corrigendum|correction)\b", title, re.I))
    )

    pub_stage = str(raw.get("publication_stage") or raw.get("stage") or "").lower().strip()
    if pub_stage == "published_journal":
        pub_stage = "published"
    if not pub_stage:
        venue_low = venue.lower()
        pt_low = pub_type.lower()
        if retracted and not is_erratum:
            pub_stage = "retracted"
        elif is_erratum:
            pub_stage = "erratum"
        elif arxiv_base or "preprint" in pt_low or "posted-content" in pt_low or any(pv in venue_low for pv in PREPRINT_VENUES):
            pub_stage = "preprint"
        elif (
            "aheadofprint" in status_txt
            or "online_first" in status_txt
            or "early_access" in status_txt
            or "early access" in pt_low
            or "online_first" in pt_low
            or (raw.get("published-online") and not raw.get("published-print"))
        ):
            pub_stage = "online_first"
        elif (doi and "arxiv" not in doi and venue) or "journal" in pt_low or "ppublish" in status_txt or "epublish" in status_txt:
            pub_stage = "published"
        elif doi and "arxiv" not in doi:
            pub_stage = "published"
        else:
            pub_stage = "unknown"

    orig_year = parse_year(raw.get("original_publication_year") or raw.get("original_year"))
    is_reissued_flag = (
        bool(raw.get("is_reissued"))
        or ("reissue" in status_txt)
        or ("republish" in status_txt)
        or bool(REISSUE_RE.search(title))
        or bool(REISSUE_RE.search(pub_type))
    )

    cites_raw = raw.get("cited_by_count")
    if cites_raw is None:
        cites_raw = raw.get("is-referenced-by-count")
    if cites_raw is None:
        cites_raw = raw.get("citedByCount")
    if cites_raw is None:
        cites_raw = raw.get("citations")
    citation_count: int | None = None
    if cites_raw is not None and str(cites_raw).strip() != "":
        try:
            citation_count = max(0, int(cites_raw))
        except (ValueError, TypeError):
            citation_count = None

    if doi:
        ckey = f"doi:{doi}"
    elif arxiv_base:
        ckey = f"arxiv:{arxiv_base}"
    elif pmid:
        ckey = f"pmid:{pmid}"
    elif pmcid:
        ckey = f"pmcid:{pmcid}"
    else:
        ckey = f"tay:{norm_title(title)}|{surname}|{year or 'unk'}"

    return {
        "record_id": rid,
        "canonical_key": ckey,
        "title": title,
        "norm_title": norm_title(title),
        "abstract": abstract,
        "doi": doi,
        "arxiv_base": arxiv_base,
        "arxiv_ver": arxiv_ver,
        "pmid": pmid,
        "pmcid": pmcid,
        "first_author_surname": surname,
        "year": year,
        "published_date": pub_date.isoformat() if pub_date else None,
        "indexed_date": idx_date.isoformat() if idx_date else None,
        "venue": venue,
        "publication_type": pub_type,
        "publication_stage": pub_stage,
        "retracted_or_erratum": retracted or is_erratum,
        "is_erratum": is_erratum,
        "is_reissued": is_reissued_flag,
        "original_publication_year": orig_year,
        "citation_count": citation_count,
        "source_db": str(raw.get("source_db") or raw.get("source") or "local_snapshot"),
        "source_channel": str(raw.get("source_channel") or default_channel),
        "raw": raw,
    }


def extract_pdf_snippet(pdf_path: Path, max_chars: int = 1200) -> dict[str, Any]:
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
    return {"path": str(pdf_path), "size_bytes": pdf_path.stat().st_size, "method": method, "snippet": text}


def load_tabular(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh, delimiter=delim)]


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
            cur = {"publication_type": val, "source_db": path.stem}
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
        elif tag in ("PY", "Y1", "DA"):
            cur.setdefault("published_date", val)
        elif tag == "DO":
            cur["doi"] = val
        elif tag in ("AB", "N2"):
            cur["abstract"] = val
        elif tag == "AN":
            cur["pmid"] = val
        elif tag == "ID":
            cur["id"] = val
        elif tag == "C1":
            cur["indexed_date"] = val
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
        rec: dict[str, Any] = {"id": citekey, "publication_type": etype, "source_db": path.stem}
        for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", body, re.DOTALL):
            k = fm.group(1).lower()
            v = WS_RE.sub(" ", (fm.group(2) or fm.group(3) or fm.group(4) or "").strip())
            if k in ("title", "journal", "booktitle", "year", "doi", "pmid", "abstract", "status", "note"):
                if k == "booktitle" and "journal" not in rec:
                    rec["journal"] = v
                else:
                    rec[k] = v
            elif k == "date":
                rec["published_date"] = v
            elif k == "eprint":
                rec["arxiv_id"] = v
            elif k == "author":
                rec["authors"] = [a.strip() for a in re.split(r"\s+and\s+", v) if a.strip()]
        records.append(rec)
    return records


def parse_xml_records(xml_path: Path) -> tuple[list[dict[str, Any]], str | None]:
    try:
        root = ET.parse(str(xml_path)).getroot()
    except ET.ParseError as exc:
        return [], str(exc)
    tag = root.tag.lower()
    if "pubmedarticleset" in tag:
        recs: list[dict[str, Any]] = []
        for art in root.findall(".//PubmedArticle"):
            pmid = (art.findtext(".//MedlineCitation/PMID") or "").strip()
            title = (art.findtext(".//Article/ArticleTitle") or "").strip()
            journal = (art.findtext(".//Article/Journal/Title") or "").strip()
            y = (art.findtext(".//Article/Journal/JournalIssue/PubDate/Year") or "").strip()
            mo = (art.findtext(".//Article/Journal/JournalIssue/PubDate/Month") or "").strip()
            da = (art.findtext(".//Article/Journal/JournalIssue/PubDate/Day") or "").strip()
            pub_str = "-".join(p for p in (y, mo, da) if p)
            if y and mo and not mo.isdigit():
                try:
                    mnum = dt.datetime.strptime(mo[:3], "%b").month
                    pub_str = f"{y}-{mnum:02d}-{int(da):02d}" if da.isdigit() else f"{y}-{mnum:02d}"
                except ValueError:
                    pub_str = y
            ab = " ".join((el.text or "").strip() for el in art.findall(".//Article/Abstract/AbstractText") if (el.text or "").strip())
            ptypes = [(pt.text or "").strip() for pt in art.findall(".//Article/PublicationTypeList/PublicationType") if (pt.text or "").strip()]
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
                if ln:
                    authors.append(f"{ln}, {fn}".strip(", "))
            recs.append({
                "id": pmid or f"PM-{len(recs) + 1}",
                "pmid": pmid,
                "doi": doi,
                "title": title,
                "journal": journal,
                "published_date": pub_str,
                "authors": authors,
                "abstract": ab,
                "publication_type": "; ".join(ptypes),
                "publication_status": pub_status,
                "source_db": "pubmed_local",
                "retracted": any("retract" in p.lower() for p in ptypes) or ("retract" in pub_status.lower()),
            })
        return recs, None

    if tag.endswith("feed") and "atom" in tag:
        ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
        recs = []
        for ent in root.findall("atom:entry", ns):
            eid = (ent.findtext("atom:id", default="", namespaces=ns) or "").strip()
            title = WS_RE.sub(" ", (ent.findtext("atom:title", default="", namespaces=ns) or "")).strip()
            pub = (ent.findtext("atom:published", default="", namespaces=ns) or "").strip()
            upd = (ent.findtext("atom:updated", default="", namespaces=ns) or "").strip()
            summary = WS_RE.sub(" ", (ent.findtext("atom:summary", default="", namespaces=ns) or "")).strip()
            doi = (ent.findtext("arxiv:doi", default="", namespaces=ns) or "").strip()
            authors = [
                (au.findtext("atom:name", default="", namespaces=ns) or "").strip()
                for au in ent.findall("atom:author", ns)
                if (au.findtext("atom:name", default="", namespaces=ns) or "").strip()
            ]
            recs.append({
                "id": eid,
                "arxiv_id": eid.split("/abs/")[-1] if "/abs/" in eid else eid,
                "doi": doi,
                "title": title,
                "published_date": pub,
                "indexed_date": upd,
                "authors": authors,
                "abstract": summary,
                "journal": "arXiv",
                "publication_type": "preprint",
                "source_db": "arxiv_local",
            })
        return recs, None
    return [], None


def extract_records_from_payload(payload: Any, default_source_db: str = "") -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                if item.get("error") or item.get("status_code") in (429, 500, 502, 503, 504):
                    errors.append(item)
                else:
                    it = dict(item)
                    if default_source_db:
                        it.setdefault("source_db", default_source_db)
                    records.append(it)
    elif isinstance(payload, dict):
        if payload.get("error") or payload.get("status_code") in (429, 500, 502, 503, 504):
            errors.append(payload)
        if isinstance(payload.get("message"), dict) and isinstance(payload["message"].get("items"), list):
            for x in payload["message"]["items"]:
                if isinstance(x, dict):
                    xc = dict(x)
                    xc.setdefault("source_db", default_source_db or "crossref_local")
                    records.append(xc)
        if isinstance(payload.get("resultList"), dict) and isinstance(payload["resultList"].get("result"), list):
            for x in payload["resultList"]["result"]:
                if isinstance(x, dict):
                    xc = dict(x)
                    xc.setdefault("source_db", default_source_db or "europepmc_local")
                    records.append(xc)
        for key in ("records", "items", "results", "entries", "articles", "papers"):
            if isinstance(payload.get(key), list):
                sdb = str(payload.get("source_db") or default_source_db or "")
                for x in payload[key]:
                    if isinstance(x, dict):
                        xc = dict(x)
                        if sdb:
                            xc.setdefault("source_db", sdb)
                        records.append(xc)
    return records, errors


def same_paper(a: dict[str, Any], b: dict[str, Any], fuzzy_thresh: float = 0.88) -> tuple[bool, str, bool]:
    """Return (is_same, match_tier, is_id_collision)."""
    for k, tier in (("doi", "exact_doi"), ("arxiv_base", "exact_arxiv_base"), ("pmid", "exact_pmid"), ("pmcid", "exact_pmcid")):
        if a[k] and b[k] and a[k] == b[k]:
            if a["norm_title"] and b["norm_title"] and title_jaccard(a["title"], b["title"]) < 0.50:
                return False, tier, True
            return True, tier, False
    if a["norm_title"] and b["norm_title"]:
        if a["norm_title"] == b["norm_title"]:
            if not a["first_author_surname"] or not b["first_author_surname"] or a["first_author_surname"] == b["first_author_surname"]:
                return True, "exact_title_author", False
        sim = title_jaccard(a["title"], b["title"])
        if sim >= fuzzy_thresh and (not a["first_author_surname"] or not b["first_author_surname"] or a["first_author_surname"] == b["first_author_surname"]):
            return True, "fuzzy_title_author", False
    return False, "", False


def make_idempotency_key(sub_id: str, win_id: str, ckey: str, uclass: str) -> str:
    raw = f"{sub_id}|{win_id}|{ckey}|{uclass}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _extract_topic_keywords(case_data: dict[str, Any], sub_cfg: dict[str, Any]) -> list[str]:
    kws: list[str] = []
    for src in (sub_cfg.get("topics"), sub_cfg.get("keywords"), case_data.get("topics"), case_data.get("keywords")):
        if isinstance(src, list):
            kws.extend(str(x).strip().lower() for x in src if str(x).strip())
        elif isinstance(src, str) and src.strip():
            kws.extend(p.strip().lower() for p in re.split(r"[,;]", src) if p.strip())
    qp = case_data.get("query_plan")
    if isinstance(qp, dict) and isinstance(qp.get("concepts"), list):
        kws.extend(str(x).strip().lower() for x in qp["concepts"] if str(x).strip())
    return list(dict.fromkeys(kws))


def _keyword_hits(item: dict[str, Any], keywords: list[str]) -> tuple[list[str], float]:
    if not keywords:
        return [], 0.0
    hay = f"{item.get('title', '')} {item.get('abstract', '')}".lower()
    matched = [kw for kw in keywords if kw in hay]
    return matched, round(len(matched) / len(keywords), 3)


def analyze_directory(input_dir: Path, lookback_grace_days: int = 2) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    case_id = str(case_data.get("case_id") or "UNKNOWN_CASE")

    sub_cfg = case_data.get("subscription") or case_data.get("subscription_config") or {}
    sub_id = str(sub_cfg.get("subscription_id") or case_data.get("subscription_id") or "SUB-DEFAULT")
    win_id = str(sub_cfg.get("window_id") or case_data.get("window_id") or "W-CURRENT")
    tz_name = str(sub_cfg.get("timezone") or case_data.get("timezone") or "UTC")
    default_tz = tz_from_name(tz_name)
    win_start = parse_date(sub_cfg.get("window_start") or case_data.get("window_start"), default_tz=default_tz)
    win_end = parse_date(sub_cfg.get("window_end") or case_data.get("window_end"), default_tz=default_tz)
    grace = int(sub_cfg.get("lookback_grace_days", lookback_grace_days))
    topic_keywords = _extract_topic_keywords(case_data, sub_cfg)

    delivered_keys: set[str] = set()
    for dk_src in (case_data.get("delivered_alert_keys"), sub_cfg.get("delivered_alert_keys")):
        if isinstance(dk_src, list):
            delivered_keys.update(str(k).strip() for k in dk_src if str(k).strip())

    prior_raw: list[dict[str, Any]] = []
    for k in ("prior_snapshot", "previous_snapshot", "baseline_records", "seen_items"):
        val = case_data.get(k)
        if isinstance(val, list):
            prior_raw.extend(x for x in val if isinstance(x, dict))
        elif isinstance(val, dict):
            r, _ = extract_records_from_payload(val)
            prior_raw.extend(r)

    current_raw: list[tuple[dict[str, Any], str]] = []
    retry_ledger: list[dict[str, Any]] = []
    for k in ("current_batch", "current_records", "candidates", "feed_results"):
        val = case_data.get(k)
        if isinstance(val, list):
            for x in val:
                if isinstance(x, dict):
                    if x.get("error") or x.get("status_code") in (429, 500, 502, 503, 504):
                        retry_ledger.append({"source": k, "detail": x})
                    else:
                        current_raw.append((x, "query_feed"))
        elif isinstance(val, dict):
            r, errs = extract_records_from_payload(val)
            for x in r:
                current_raw.append((x, "query_feed"))
            for e in errs:
                retry_ledger.append({"source": k, "detail": e})

    for rnd in case_data.get("search_rounds", []) or []:
        if isinstance(rnd, dict):
            if rnd.get("error") or rnd.get("status") == "error":
                retry_ledger.append({"source": rnd.get("round_id", "round"), "detail": rnd})
            for x in rnd.get("results", []) or []:
                if isinstance(x, dict):
                    x_copy = dict(x)
                    x_copy.setdefault("source_db", rnd.get("source_db", "search_round"))
                    current_raw.append((x_copy, "query_feed"))

    for imp in case_data.get("incremental_import_states", []) or []:
        if isinstance(imp, dict):
            for x in imp.get("records", []) or []:
                if isinstance(x, dict):
                    x_copy = dict(x)
                    x_copy.setdefault("source_db", imp.get("source_db", "organizer_local_import"))
                    current_raw.append((x_copy, "organizer_local_import"))

    inventory: dict[str, Any] = {
        "json_files": [],
        "jsonl_files": [],
        "bib_files": [],
        "ris_files": [],
        "xml_files": [],
        "csv_tsv_files": [],
        "pdf_files": [],
    }
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        if suf == ".json":
            inventory["json_files"].append(rel)
            try:
                pay = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(pay, dict) and isinstance(pay.get("delivered_alert_keys"), list):
                    delivered_keys.update(str(k).strip() for k in pay["delivered_alert_keys"] if str(k).strip())
                r, errs = extract_records_from_payload(pay, default_source_db=p.stem)
                ch = "organizer_local_import" if "import" in rel.lower() else "query_feed"
                if "prior" in rel.lower() or "baseline" in rel.lower() or "snapshot_prev" in rel.lower():
                    prior_raw.extend(r)
                else:
                    for x in r:
                        current_raw.append((x, ch))
                    for e in errs:
                        retry_ledger.append({"source": rel, "detail": e})
            except (OSError, json.JSONDecodeError) as exc:
                retry_ledger.append({"source": rel, "detail": str(exc)})
        elif suf in (".jsonl", ".ndjson"):
            inventory["jsonl_files"].append(rel)
            for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.strip():
                    try:
                        obj = json.loads(ln)
                        if isinstance(obj, dict):
                            obj.setdefault("source_db", p.stem)
                            current_raw.append((obj, "query_feed"))
                    except json.JSONDecodeError as exc:
                        retry_ledger.append({"source": rel, "detail": str(exc)})
        elif suf == ".bib":
            inventory["bib_files"].append(rel)
            for rec in parse_bib_records(p):
                current_raw.append((rec, "query_feed"))
        elif suf == ".ris":
            inventory["ris_files"].append(rel)
            for rec in parse_ris_records(p):
                current_raw.append((rec, "query_feed"))
        elif suf == ".xml":
            inventory["xml_files"].append(rel)
            xml_recs, xml_err = parse_xml_records(p)
            if xml_err:
                retry_ledger.append({"source": rel, "detail": f"XML parse error: {xml_err}"})
            for rec in xml_recs:
                current_raw.append((rec, "query_feed"))
        elif suf in (".csv", ".tsv"):
            inventory["csv_tsv_files"].append(rel)
            for row in load_tabular(p):
                row.setdefault("source_db", p.stem)
                current_raw.append((row, "query_feed"))
        elif suf == ".pdf":
            inventory["pdf_files"].append(extract_pdf_snippet(p))

    prior_items = [extract_record(r, i + 1, "prior_snapshot", default_tz=default_tz) for i, r in enumerate(prior_raw)]
    current_items = [extract_record(r, i + 1, ch, default_tz=default_tz) for i, (r, ch) in enumerate(current_raw)]

    # Order current items inside clusters so highest-stage copy (retracted > published > online_first > preprint)
    # acts as canonical representative regardless of input file order.
    clusters: list[list[int]] = []
    uncertainties: list[dict[str, Any]] = []
    seen_collision_pairs: set[tuple[str, str]] = set()
    colliding_indices: set[int] = set()
    for i, item in enumerate(current_items):
        placed = False
        for cl in clusters:
            rep = current_items[cl[0]]
            ok, tier, is_col = same_paper(item, rep)
            if is_col:
                colliding_indices.add(i)
                pair = tuple(sorted((item["record_id"], rep["record_id"])))
                if pair not in seen_collision_pairs:
                    seen_collision_pairs.add(pair)
                    uncertainties.append({
                        "issue_type": "identifier_conflict",
                        "description": f"Identifier collision ({tier}) between {item['record_id']} and {rep['record_id']} with divergent titles; kept separate.",
                        "manual_review_target": f"record:{item['record_id']}",
                    })
            elif ok:
                cl.append(i)
                placed = True
                break
        if not placed:
            clusters.append([i])

    ordered_indices: list[int] = []
    for cl in clusters:
        cl_sorted = sorted(
            cl,
            key=lambda idx: (
                STAGE_RANK.get(current_items[idx]["publication_stage"], 0),
                1 if current_items[idx]["doi"] else 0,
                current_items[idx]["arxiv_ver"],
            ),
            reverse=True,
        )
        ordered_indices.extend(cl_sorted)

    counts = {
        "raw_current_records": len(current_items),
        "unique_canonical_items": 0,
        "new_discovery": 0,
        "version_update": 0,
        "retraction_or_erratum": 0,
        "delayed_ingest_backfill": 0,
        "old_literature_noise": 0,
        "duplicate_suppressed": 0,
        "unclassified_or_error": 0,
    }
    freshness_breakdown = {
        "published": 0,
        "online_first": 0,
        "preprint": 0,
        "new_since_last_run": 0,
        "superseded_preprint": 0,
        "stale_unverified": 0,
    }

    seen_in_batch: list[dict[str, Any]] = []
    tracked_items: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    superseded_preprints: list[dict[str, Any]] = []
    version_chains: list[dict[str, Any]] = []
    false_freshness_guards: list[dict[str, Any]] = []
    ranked_discoveries: list[dict[str, Any]] = []

    for idx in ordered_indices:
        cur = current_items[idx]
        batch_dup_of = None
        batch_match_tier = ""
        for prev in seen_in_batch:
            ok, tier, _ = same_paper(cur, prev)
            if ok:
                batch_dup_of = prev
                batch_match_tier = tier
                break

        cutoff_tag = ""
        if batch_dup_of is not None:
            is_superseded_pre = (
                cur["publication_stage"] == "preprint"
                and batch_dup_of["publication_stage"] in ("published", "online_first")
            ) or (
                cur["arxiv_ver"] and batch_dup_of["arxiv_ver"] and cur["arxiv_ver"] < batch_dup_of["arxiv_ver"]
            )
            if is_superseded_pre:
                uclass = "duplicate_suppressed"
                cutoff_tag = "superseded_preprint"
                reason = f"Preprint {cur['record_id']} superseded in-batch by {batch_dup_of['publication_stage']} {batch_dup_of['canonical_key']} ({batch_match_tier})."
                superseded_preprints.append({
                    "preprint_record_id": cur["record_id"],
                    "preprint_key": cur["canonical_key"],
                    "superseded_by_key": batch_dup_of["canonical_key"],
                    "superseded_by_stage": batch_dup_of["publication_stage"],
                    "match_basis": batch_match_tier,
                })
                version_chains.append({
                    "canonical_key": batch_dup_of["canonical_key"],
                    "from_stage": cur["publication_stage"],
                    "to_stage": batch_dup_of["publication_stage"],
                    "preprint_id": cur["arxiv_base"] or cur["record_id"],
                    "published_doi": batch_dup_of["doi"],
                })
            else:
                uclass = "duplicate_suppressed"
                cutoff_tag = "duplicate_suppressed"
                reason = f"Cross-source duplicate of {batch_dup_of['canonical_key']} ({batch_match_tier})."
            canonical_key = batch_dup_of["canonical_key"]
        else:
            seen_in_batch.append(cur)
            canonical_key = (
                f"{cur['canonical_key']}#conflict:{cur['record_id']}"
                if idx in colliding_indices
                else cur["canonical_key"]
            )

            prior_match = None
            prior_tier = ""
            for p in prior_items:
                ok, tier, is_col = same_paper(cur, p)
                if is_col:
                    uncertainties.append({
                        "issue_type": "identifier_conflict",
                        "description": f"Prior snapshot ID collision ({tier}) with {cur['record_id']}; kept separate.",
                        "manual_review_target": f"record:{cur['record_id']}",
                    })
                elif ok:
                    prior_match = p
                    prior_tier = tier
                    break

            pub_d = parse_date(cur["published_date"], default_tz=default_tz)
            idx_d = parse_date(cur["indexed_date"], default_tz=default_tz)

            if cur["retracted_or_erratum"]:
                uclass = "retraction_or_erratum"
                cutoff_tag = "retraction_or_erratum_alert"
                reason = "Record flagged retracted/withdrawn/erratum."
                if win_start is not None and ((pub_d and pub_d >= win_start) or (idx_d and idx_d >= win_start)):
                    false_freshness_guards.append({
                        "record_id": cur["record_id"],
                        "canonical_key": canonical_key,
                        "guard_type": "retracted_masquerade",
                        "reason": "Retracted/erratum record carried recent date in window; blocked from new_discovery.",
                    })
            elif cur["is_reissued"] or (
                win_start is not None and cur["original_publication_year"] is not None and cur["original_publication_year"] < win_start.year - 1
            ):
                if idx_d is not None and win_start is not None and idx_d >= win_start and (win_end is None or idx_d <= win_end):
                    uclass = "delayed_ingest_backfill"
                    cutoff_tag = "delayed_ingest_backfill"
                else:
                    uclass = "old_literature_noise"
                    cutoff_tag = "old_literature_noise"
                reason = f"Reissued/republished older work (orig_year={cur['original_publication_year']}); guarded against false freshness."
                false_freshness_guards.append({
                    "record_id": cur["record_id"],
                    "canonical_key": canonical_key,
                    "guard_type": "reissued_old_work",
                    "reason": reason,
                })
            elif prior_match is not None:
                upgraded = (
                    (prior_match["publication_stage"] == "preprint" and cur["publication_stage"] in ("published", "online_first"))
                    or (prior_match["publication_stage"] == "online_first" and cur["publication_stage"] == "published")
                    or (cur["arxiv_ver"] and prior_match["arxiv_ver"] and cur["arxiv_ver"] != prior_match["arxiv_ver"])
                    or (bool(cur["doi"]) and not prior_match["doi"])
                )
                if upgraded:
                    uclass = "version_update"
                    cutoff_tag = "new_since_last_run"
                    reason = (
                        f"Matched prior {prior_match['canonical_key']} ({prior_tier}); "
                        f"stage {prior_match['publication_stage']}->{cur['publication_stage']}, "
                        f"ver {prior_match['arxiv_ver'] or '-'}->{cur['arxiv_ver'] or '-'}."
                    )
                    canonical_key = prior_match["canonical_key"]
                    if prior_match["publication_stage"] == "preprint":
                        superseded_preprints.append({
                            "preprint_record_id": prior_match["record_id"],
                            "preprint_key": prior_match["canonical_key"],
                            "superseded_by_key": cur["canonical_key"],
                            "superseded_by_stage": cur["publication_stage"],
                            "match_basis": prior_tier,
                        })
                        version_chains.append({
                            "canonical_key": canonical_key,
                            "from_stage": prior_match["publication_stage"],
                            "to_stage": cur["publication_stage"],
                            "preprint_id": prior_match["arxiv_base"] or prior_match["record_id"],
                            "published_doi": cur["doi"],
                        })
                else:
                    uclass = "duplicate_suppressed"
                    cutoff_tag = "duplicate_suppressed"
                    reason = f"Already present in prior_snapshot ({prior_match['canonical_key']}, {prior_tier}) with no version upgrade."
                    canonical_key = prior_match["canonical_key"]
            else:
                if win_start is not None:
                    grace_start = win_start - dt.timedelta(days=grace)
                    if pub_d is not None:
                        if pub_d >= grace_start and (win_end is None or pub_d <= win_end):
                            uclass = "new_discovery"
                            cutoff_tag = "new_since_last_run"
                            reason = f"Unseen in prior_snapshot; published_date {pub_d.isoformat()} within window."
                        elif pub_d < grace_start:
                            if idx_d is not None and idx_d >= win_start and (win_end is None or idx_d <= win_end):
                                uclass = "delayed_ingest_backfill"
                                cutoff_tag = "delayed_ingest_backfill"
                                reason = (
                                    f"published_date {pub_d.isoformat()} predates window_start {win_start.isoformat()}, "
                                    f"while indexed_date {idx_d.isoformat()} falls in window."
                                )
                                false_freshness_guards.append({
                                    "record_id": cur["record_id"],
                                    "canonical_key": canonical_key,
                                    "guard_type": "backfill_without_novelty",
                                    "reason": reason,
                                })
                            else:
                                uclass = "old_literature_noise"
                                cutoff_tag = "old_literature_noise"
                                reason = f"published_date {pub_d.isoformat()} predates window_start {win_start.isoformat()}."
                        else:
                            uclass = "old_literature_noise"
                            cutoff_tag = "old_literature_noise"
                            reason = f"published_date {pub_d.isoformat()} falls outside window_end."
                    elif idx_d is not None:
                        if idx_d >= win_start and (win_end is None or idx_d <= win_end):
                            uclass = "new_discovery"
                            cutoff_tag = "new_since_last_run"
                            reason = f"Unseen in prior_snapshot; indexed_date {idx_d.isoformat()} in window (published_date missing)."
                            uncertainties.append({
                                "issue_type": "missing_published_date",
                                "description": f"Record {cur['record_id']} lacks published_date; classified via indexed_date.",
                                "manual_review_target": f"record:{cur['record_id']}",
                            })
                        else:
                            uclass = "old_literature_noise"
                            cutoff_tag = "stale_unverified"
                            reason = f"indexed_date {idx_d.isoformat()} outside window with missing published_date."
                    else:
                        uclass = "unclassified_or_error"
                        cutoff_tag = "stale_unverified"
                        reason = "Both published_date and indexed_date missing; cannot verify window membership."
                        uncertainties.append({
                            "issue_type": "missing_dates",
                            "description": f"Record {cur['record_id']} lacks both published_date and indexed_date.",
                            "manual_review_target": f"record:{cur['record_id']}",
                        })
                else:
                    uclass = "new_discovery"
                    cutoff_tag = "new_since_last_run"
                    reason = "Unseen in prior_snapshot (no explicit window_start bound supplied)."

        counts[uclass] += 1
        if cur["publication_stage"] in ("published", "online_first", "preprint"):
            freshness_breakdown[cur["publication_stage"]] += 1
        if cutoff_tag in ("new_since_last_run", "superseded_preprint", "stale_unverified"):
            freshness_breakdown[cutoff_tag] += 1

        emit_alert = uclass in ("new_discovery", "version_update", "retraction_or_erratum")
        kw_hits, kw_rel = _keyword_hits(cur, topic_keywords)
        cite_vel: float | None = None
        if cur["citation_count"] is not None:
            ref_end = win_end or dt.date.today()
            pub_d_val = parse_date(cur["published_date"], default_tz=default_tz)
            age_days = max(30, (ref_end - pub_d_val).days) if pub_d_val else 30
            cite_vel = round(cur["citation_count"] / max(age_days / 30.0, 1.0), 3)

        stage_w = VENUE_FRESHNESS_WEIGHT.get(cur["publication_stage"], 0.5)
        recency_w = 1.0
        if win_start and win_end and cur["published_date"]:
            pd = parse_date(cur["published_date"], default_tz=default_tz)
            span = max(1, (win_end - win_start).days)
            if pd:
                recency_w = max(0.2, min(1.0, 1.0 - max(0, (win_end - pd).days) / (span * 2.0)))
        vel_bonus = min(0.2, (cite_vel or 0.0) * 0.02)
        rank_score = round(0.45 * stage_w + 0.30 * (kw_rel if topic_keywords else 0.5) + 0.15 * recency_w + vel_bonus, 4)

        entry = {
            "record_id": cur["record_id"],
            "canonical_key": canonical_key,
            "title": cur["title"],
            "doi": cur["doi"],
            "arxiv_base": cur["arxiv_base"],
            "arxiv_ver": cur["arxiv_ver"],
            "published_date": cur["published_date"],
            "indexed_date": cur["indexed_date"],
            "venue": cur["venue"],
            "publication_stage": cur["publication_stage"],
            "source_db": cur["source_db"],
            "source_channel": cur["source_channel"],
            "update_class": uclass,
            "cutoff_delta_tag": cutoff_tag,
            "classification_reason": reason,
            "keyword_hits": kw_hits,
            "citation_count": cur["citation_count"],
            "citation_velocity_per_month": cite_vel,
            "freshness_rank_score": rank_score,
            "alert_emitted": emit_alert,
        }
        tracked_items.append(entry)

        if emit_alert:
            prio = "critical" if uclass == "retraction_or_erratum" else ("high" if uclass == "new_discovery" else "medium")
            ikey = make_idempotency_key(sub_id, win_id, canonical_key, uclass)
            already_notified = ikey in delivered_keys
            alerts.append({
                "canonical_key": canonical_key,
                "record_id": cur["record_id"],
                "title": cur["title"],
                "update_class": uclass,
                "cutoff_delta_tag": cutoff_tag,
                "publication_stage": cur["publication_stage"],
                "priority": prio,
                "source_channel": cur["source_channel"],
                "idempotency_key": ikey,
                "already_notified": already_notified,
            })

            if uclass in ("new_discovery", "version_update"):
                ranked_discoveries.append({
                    "canonical_key": canonical_key,
                    "record_id": cur["record_id"],
                    "title": cur["title"],
                    "venue": cur["venue"],
                    "publication_stage": cur["publication_stage"],
                    "update_class": uclass,
                    "keyword_relevance": kw_rel,
                    "keyword_hits": kw_hits,
                    "citation_count": cur["citation_count"],
                    "citation_velocity_per_month": cite_vel,
                    "freshness_rank_score": rank_score,
                })

        if uclass == "retraction_or_erratum":
            uncertainties.append({
                "issue_type": "retraction_alert",
                "description": f"{cur['record_id']} ({canonical_key}) flagged as retraction/erratum.",
                "manual_review_target": f"canonical:{canonical_key}",
            })

    ranked_discoveries.sort(key=lambda r: (r["freshness_rank_score"], r.get("citation_velocity_per_month") or 0.0), reverse=True)
    for r_idx, r_item in enumerate(ranked_discoveries, start=1):
        r_item["rank"] = r_idx

    # Topic keyword velocity across prior_snapshot vs current_batch
    topic_velocity: list[dict[str, Any]] = []
    for kw in topic_keywords:
        p_cnt = sum(1 for p in prior_items if kw in f"{p.get('title', '')} {p.get('abstract', '')}".lower())
        c_cnt = sum(1 for ti in tracked_items if ti["update_class"] in ("new_discovery", "version_update") and kw in ti.get("keyword_hits", []))
        topic_velocity.append({
            "keyword": kw,
            "prior_hits": p_cnt,
            "current_actionable_hits": c_cnt,
            "net_delta": c_cnt,
        })

    counts["unique_canonical_items"] = len({x["canonical_key"] for x in tracked_items})
    if retry_ledger:
        uncertainties.append({
            "issue_type": "source_fetch_errors",
            "description": f"Observed {len(retry_ledger)} upstream fetch/rate-limit/parse error(s).",
            "manual_review_target": "retry_ledger",
        })

    monitoring_digest = {
        "total_actionable_alerts": len(alerts),
        "new_alerts_to_send": sum(1 for a in alerts if not a["already_notified"]),
        "suppressed_already_notified": sum(1 for a in alerts if a["already_notified"]),
        "suppressed_duplicates_count": counts["duplicate_suppressed"],
        "superseded_preprints_count": len(superseded_preprints),
        "false_freshness_blocked_count": len(false_freshness_guards),
        "stale_unverified_count": freshness_breakdown["stale_unverified"],
        "query_feed_actionable_count": sum(1 for a in alerts if a["source_channel"] == "query_feed"),
        "organizer_local_import_count": sum(1 for t in tracked_items if t["source_channel"] == "organizer_local_import"),
        "top_ranked_keys": [r["canonical_key"] for r in ranked_discoveries[:3]],
    }

    has_blocking_unc = bool(retry_ledger) or counts["retraction_or_erratum"] > 0 or counts["unclassified_or_error"] > 0 or any(
        u.get("issue_type") in ("identifier_conflict", "missing_dates", "missing_published_date", "source_fetch_errors", "retraction_alert")
        for u in uncertainties
    )
    status = "partial" if has_blocking_unc else "success"

    return {
        "case_id": case_id,
        "status": status,
        "output_contract": case_data.get("output_contract", {}),
        "subscription_summary": {
            "subscription_id": sub_id,
            "window_id": win_id,
            "window_start": win_start.isoformat() if win_start else None,
            "window_end": win_end.isoformat() if win_end else None,
            "timezone": tz_name,
            "prior_snapshot_count": len(prior_items),
            "topic_keywords": topic_keywords,
        },
        "delta_counts": counts,
        "freshness_breakdown": freshness_breakdown,
        "tracked_items": tracked_items,
        "ranked_discoveries": ranked_discoveries,
        "topic_velocity": topic_velocity,
        "superseded_preprints": superseded_preprints,
        "version_chains": version_chains,
        "false_freshness_guards": false_freshness_guards,
        "alerts": alerts,
        "monitoring_digest": monitoring_digest,
        "retry_ledger": retry_ledger,
        "uncertainties": uncertainties,
        "inventory": inventory,
        "boundary_disclosure": {
            "live_remote_coverage": "not_checked_offline",
            "incremental_import_separated": True,
        },
    }


def render_markdown(data: dict[str, Any]) -> str:
    dc = data["delta_counts"]
    md = data.get("monitoring_digest", {})
    lines = [
        f"# Literature Discovery & Tracking Report (`{data['case_id']}`)",
        "",
        f"- **Subscription**: `{data['subscription_summary']['subscription_id']}` | Window `{data['subscription_summary']['window_id']}` (`{data['subscription_summary']['window_start']}` .. `{data['subscription_summary']['window_end']}` {data['subscription_summary']['timezone']})",
        f"- **Prior Snapshot**: {data['subscription_summary']['prior_snapshot_count']} | **Raw Current**: {dc['raw_current_records']} | **Unique Canonical**: {dc['unique_canonical_items']}",
        f"- **Deltas**: new_discovery={dc['new_discovery']}, version_update={dc['version_update']}, retraction_or_erratum={dc['retraction_or_erratum']}, delayed_ingest_backfill={dc['delayed_ingest_backfill']}, old_literature_noise={dc['old_literature_noise']}, duplicate_suppressed={dc['duplicate_suppressed']}, unclassified_or_error={dc['unclassified_or_error']}",
        f"- **Digest**: new_alerts_to_send={md.get('new_alerts_to_send', 0)}, superseded_preprints={md.get('superseded_preprints_count', 0)}, false_freshness_blocked={md.get('false_freshness_blocked_count', 0)}",
        "",
        "## Emitted Alerts",
    ]
    if not data["alerts"]:
        lines.append("- None")
    else:
        for a in data["alerts"]:
            lines.append(f"- `[{a['priority']}]` `{a['update_class']}` `{a['canonical_key']}` (stage=`{a.get('publication_stage', '')}`, key=`{a['idempotency_key']}`): {a['title']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze incremental literature discovery & tracking.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    res = analyze_directory(Path(args.input_dir))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(f"Wrote tracking analysis to {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
