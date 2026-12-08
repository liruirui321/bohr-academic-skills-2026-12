#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) incremental literature discovery & tracking
analyzer for challenge-1e85736f.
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
PREPRINT_DOIS = ("10.1101/", "10.48550/", "10.26434/", "10.21203/", "10.2139/")
REISSUE_RE = re.compile(r"\b(?:reissued|republished|republication of|reprint of|facsimile edition)\b", re.I)
RETRACT_ERRAT_RE = re.compile(r"(?:retract|withdraw|errat|corrigend|expression of concern|correction to)", re.I)
DEGRADED_STATES = {"rate_limited", "unavailable", "schema_changed", "partial_timeout", "error", "failed"}
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", "node_modules"}
STAGE_RANK = {"retracted": 5, "erratum": 4, "published": 3, "online_first": 2, "preprint": 1, "unknown": 0}
VENUE_WEIGHT = {"published": 1.0, "online_first": 0.9, "preprint": 0.7, "erratum": 0.5, "retracted": 0.0, "unknown": 0.5}


def _first(d: dict[str, Any], *keys: str, default: Any = None) -> Any:
    return next((d[k] for k in keys if d.get(k) not in (None, "", [])), default)


def _has_non_hidden(d: Path) -> bool:
    return d.exists() and d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Resolve input dir across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]."""
    if explicit and Path(explicit).is_dir():
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials"):
        if _has_non_hidden(cand):
            return cand, True
    return Path.cwd(), False


def tz_from_name(tz_name: str) -> dt.tzinfo:
    s = (tz_name or "UTC").strip()
    if s.upper() in ("UTC", "Z", "GMT"):
        return dt.timezone.utc
    if m := re.match(r"^(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d{2}))?$", s, re.I):
        sign = 1 if m.group(1) == "+" else -1
        return dt.timezone(sign * dt.timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0)))
    try:
        return ZoneInfo(s)
    except ZoneInfoNotFoundError:
        return dt.timezone.utc


def norm_doi(val: Any) -> str:
    return DOI_PREFIX_RE.sub("", str(val or "").strip()).lower().strip()


def norm_id(val: Any) -> str:
    return re.sub(r"\s+", "", str(val)).upper().strip() if val is not None else ""


def parse_arxiv(val: Any) -> tuple[str, str]:
    if not val:
        return "", ""
    s = re.sub(r"\.pdf$", "", ARXIV_PREFIX_RE.sub("", str(val).strip()).strip(), flags=re.I)
    m = ARXIV_VER_RE.match(s)
    return (m.group(1).lower(), m.group(2).lower()) if m else (s.lower(), "")


def norm_title(val: Any) -> str:
    return WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", str(val or "").lower().replace("_", " "))).strip()


def title_jaccard(t1: str, t2: str) -> float:
    def _toks(t: str) -> set[str]:
        nt = norm_title(t)
        if not nt:
            return set()
        toks = set(nt.split())
        if CJK_RE.search(nt):
            cjk = "".join(CJK_RE.findall(nt))
            toks.update(cjk[i:i + w] for w in (1, 2) for i in range(max(0, len(cjk) - w + 1)))
        return toks
    s1, s2 = _toks(t1), _toks(t2)
    return (len(s1 & s2) / len(s1 | s2)) if (s1 and s2) else 0.0


def parse_author_sig(authors: Any) -> tuple[str, str, frozenset[str]]:
    """Extract (surname, first_given_token, token_set) for homonym-safe matching."""
    if not authors:
        return "", "", frozenset()
    if isinstance(authors, list):
        first = authors[0]
        if isinstance(first, dict):
            au = first.get("author") if isinstance(first.get("author"), dict) else {}
            name = f"{first['family']}, {first['given']}" if (first.get("family") and first.get("given")) else str(au.get("display_name") or _first(first, "family", "last", "name", default=""))
        else:
            name = str(first)
    else:
        name = str(authors).split(";")[0].split(" and ")[0]
    name = name.strip()
    if not name:
        return "", "", frozenset()
    if CJK_RE.search(name) and "," not in name and " " not in name:
        return name.lower(), "", frozenset([name.lower()])
    if "," in name:
        sur_raw, giv_raw = name.split(",", 1)
        sur, giv = norm_title(sur_raw), norm_title(giv_raw).split()
        return sur, (giv[0] if giv else ""), frozenset([sur, *giv])
    parts = norm_title(name).split()
    return (parts[-1], parts[0] if len(parts) > 1 else "", frozenset(parts)) if parts else ("", "", frozenset())


def authors_compatible(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Block homonym merges (e.g. Wang, Li vs Wang, Lei) while matching initials."""
    sa, ga, ta = a["author_sig"]
    sb, gb, tb = b["author_sig"]
    if not sa or not sb:
        return True
    if CJK_RE.search(sa) or CJK_RE.search(sb):
        return sa == sb
    if sa != sb:
        return len(ta) == 2 and len(tb) == 2 and ta == tb
    if not ga or not gb:
        return True
    return (ga[0] == gb[0]) if (len(ga) == 1 or len(gb) == 1) else (ga == gb)


def parse_date(val: Any, default_tz: dt.tzinfo = dt.timezone.utc) -> dt.date | None:
    if val is None:
        return None
    if isinstance(val, dict) and "date-parts" in val and (parts := val.get("date-parts", [[]])[0]):
        try:
            return dt.date(int(parts[0]), int(parts[1]) if len(parts) > 1 else 1, int(parts[2]) if len(parts) > 2 else 1)
        except ValueError:
            return None
    s = str(val).strip()
    if m_ts := re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})[T\s](\d{1,2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:?\d{2})?", s, re.I):
        try:
            tz = tz_from_name(m_ts.group(7)) if m_ts.group(7) else default_tz
            return dt.datetime(int(m_ts.group(1)), int(m_ts.group(2)), int(m_ts.group(3)), int(m_ts.group(4)), int(m_ts.group(5)), int(m_ts.group(6) or 0), tzinfo=tz).astimezone(dt.timezone.utc).date()
        except ValueError:
            return None
    for pat, ymd in ((r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", 3), (r"\b(\d{4})-(\d{1,2})\b", 2), (r"\b(19\d{2}|20\d{2})\b", 1)):
        if m := re.search(pat, s):
            try:
                return dt.date(int(m.group(1)), int(m.group(2)) if ymd >= 2 else 1, int(m.group(3)) if ymd == 3 else 1)
            except ValueError:
                return None
    return None


def _reconstruct_abs(inv_idx: Any) -> str:
    if not isinstance(inv_idx, dict) or not inv_idx:
        return ""
    pos = {p: str(w) for w, ps in inv_idx.items() if isinstance(ps, list) for p in ps if isinstance(p, int)}
    return " ".join(pos[i] for i in sorted(pos))


def extract_record(raw: dict[str, Any], idx: int, default_channel: str = "query_feed", default_tz: dt.tzinfo = dt.timezone.utc) -> dict[str, Any]:
    rid = str(_first(raw, "record_id", "ref_id", "id", "uid", "EID", default=f"REC-{idx:03d}"))
    t_raw = _first(raw, "title", "paper_title", "display_name", "TI", "Article Title", default="")
    title = str(t_raw[0] if isinstance(t_raw, list) and t_raw else t_raw).strip()
    abstract = str(_first(raw, "abstract", "abstractText", "summary", "AB", default="") or _reconstruct_abs(raw.get("abstract_inverted_index"))).strip()
    ids = raw.get("ids") if isinstance(raw.get("ids"), dict) else {}
    doi = norm_doi(_first(raw, "doi", "DOI", "prism:doi", default=ids.get("doi")))
    pmid = norm_id(_first(raw, "pmid", "PMID", default=ids.get("pmid")))
    pmcid = norm_id(_first(raw, "pmcid", "PMCID", default=ids.get("pmcid")))
    arxiv_base, arxiv_ver = parse_arxiv(_first(raw, "arxiv_id", "arxiv", default=ids.get("arxiv")))
    arxiv_ver = arxiv_ver or str(raw.get("version") or "").strip().lower()

    pub_date = parse_date(_first(raw, "published_date", "pub_date", "published-print", "published-online", "published", "issued", "firstPublicationDate", "publication_date", "publication_year", "year"), default_tz)
    idx_date = parse_date(_first(raw, "indexed_date", "created_date", "deposited_date", "firstIndexDate", "dateOfCreation", "created"), default_tz)
    year = pub_date.year if pub_date else (d.year if (d := parse_date(_first(raw, "year", "publication_year"))) else None)
    author_sig = parse_author_sig(_first(raw, "authors", "author", "authorString", "authorships"))
    psrc = (raw.get("primary_location") or {}).get("source") if isinstance(raw.get("primary_location"), dict) and isinstance((raw.get("primary_location") or {}).get("source"), dict) else {}
    v_raw = _first(raw, "journal", "venue", "container-title", "journalTitle", default=psrc.get("display_name") or "")
    venue = str(v_raw[0] if isinstance(v_raw, list) and v_raw else v_raw).strip()
    pub_type = str(_first(raw, "publication_type", "type", "pubType", default="")).strip()
    status_txt = str(_first(raw, "status", "record_status", "update_type", "publication_status", default="")).lower()

    retracted = bool(raw.get("retracted") or raw.get("is_retracted") or RETRACT_ERRAT_RE.search(status_txt) or RETRACT_ERRAT_RE.search(pub_type) or re.match(r"^\[?(?:retracted|withdrawn|retraction|erratum|corrigendum|correction)\b", title, re.I))
    is_erratum = bool(raw.get("is_erratum") or any(k in status_txt or k in pub_type.lower() for k in ("errat", "corrigend", "correction")) or re.match(r"^\[?(?:erratum|corrigendum|correction)\b", title, re.I))
    pub_stage = str(_first(raw, "publication_stage", "stage", default="")).lower().strip()
    if pub_stage == "published_journal":
        pub_stage = "published"
    if not pub_stage:
        vlow, ptlow = venue.lower(), pub_type.lower()
        if retracted and not is_erratum:
            pub_stage = "retracted"
        elif is_erratum:
            pub_stage = "erratum"
        elif arxiv_base or "preprint" in ptlow or "posted-content" in ptlow or any(pv in vlow for pv in PREPRINT_VENUES) or any(doi.startswith(p) for p in PREPRINT_DOIS):
            pub_stage = "preprint"
        elif any(k in status_txt for k in ("aheadofprint", "online_first", "early_access")) or any(k in ptlow for k in ("early access", "online_first")) or (raw.get("published-online") and not raw.get("published-print")):
            pub_stage = "online_first"
        elif (doi and "arxiv" not in doi) or "journal" in ptlow or "ppublish" in status_txt or "epublish" in status_txt:
            pub_stage = "published"
        else:
            pub_stage = "unknown"

    orig_d = parse_date(_first(raw, "original_publication_year", "original_year"))
    is_reissued = bool(raw.get("is_reissued") or "reissue" in status_txt or "republish" in status_txt or REISSUE_RE.search(title) or REISSUE_RE.search(pub_type))
    cites_raw = _first(raw, "cited_by_count", "is-referenced-by-count", "citedByCount", "citations")
    try:
        citation_count = max(0, int(cites_raw)) if (cites_raw is not None and str(cites_raw).strip() != "") else None
    except (ValueError, TypeError):
        citation_count = None
    author_key = f"{author_sig[0]}_{author_sig[1]}" if author_sig[1] else author_sig[0]
    ckey = f"doi:{doi}" if doi else (f"arxiv:{arxiv_base}" if arxiv_base else (f"pmid:{pmid}" if pmid else (f"pmcid:{pmcid}" if pmcid else f"tay:{norm_title(title)}|{author_key}|{year or 'unk'}")))
    return {
        "record_id": rid, "canonical_key": ckey, "title": title, "norm_title": norm_title(title), "abstract": abstract,
        "doi": doi, "arxiv_base": arxiv_base, "arxiv_ver": arxiv_ver, "pmid": pmid, "pmcid": pmcid,
        "first_author_surname": author_sig[0], "author_sig": author_sig, "year": year,
        "published_date": pub_date.isoformat() if pub_date else None, "indexed_date": idx_date.isoformat() if idx_date else None,
        "venue": venue, "publication_type": pub_type, "publication_stage": pub_stage,
        "retracted_or_erratum": retracted or is_erratum, "is_erratum": is_erratum, "is_reissued": is_reissued,
        "original_publication_year": orig_d.year if orig_d else None, "citation_count": citation_count,
        "source_db": str(_first(raw, "source_db", "source", default="local_snapshot")),
        "source_channel": str(raw.get("source_channel") or default_channel),
        "source_file": str(raw.get("source_file") or "case.json"),
    }


def extract_pdf_snippet(pdf_path: Path, max_chars: int = 1200) -> dict[str, Any]:
    pdftotext, text, method = shutil.which("pdftotext"), "", "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                text, method = proc.stdout[:max_chars], "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {"path": str(pdf_path), "size_bytes": pdf_path.stat().st_size, "method": method, "snippet": text}


def parse_ris_records(path: Path) -> list[dict[str, Any]]:
    records, cur, authors = [], {}, []
    ris_map = {"TI": "title", "T1": "title", "DO": "doi", "AB": "abstract", "N2": "abstract", "AN": "pmid", "ID": "id", "C1": "indexed_date"}
    for line in (ln.rstrip() for ln in path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()):
        if not (m := re.match(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$", line)):
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur, authors = {"publication_type": val, "source_db": path.stem}, []
        elif tag == "ER":
            if authors:
                cur["authors"] = authors
            if cur:
                records.append(cur)
            cur, authors = {}, []
        elif tag in ris_map:
            cur[ris_map[tag]] = val
        elif tag in ("AU", "A1"):
            authors.append(val)
        elif tag in ("JO", "JF", "T2"):
            cur.setdefault("journal", val)
        elif tag in ("PY", "Y1", "DA"):
            cur.setdefault("published_date", val)
    if cur:
        records.append({**cur, "authors": authors} if authors else cur)
    return records


def parse_bib_records(path: Path) -> list[dict[str, Any]]:
    text, records = path.read_text(encoding="utf-8", errors="replace"), []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", text):
        i, depth = m.end(), 1
        while i < len(text) and depth > 0:
            depth += (1 if text[i] == "{" else (-1 if text[i] == "}" else 0))
            i += 1
        body = text[m.end():i - 1] if depth == 0 else text[m.end():]
        rec: dict[str, Any] = {"id": m.group(2), "publication_type": m.group(1).lower(), "source_db": path.stem}
        for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", body, re.DOTALL):
            k, v = fm.group(1).lower(), WS_RE.sub(" ", (fm.group(2) or fm.group(3) or fm.group(4) or "").strip())
            if k == "booktitle" and "journal" not in rec:
                rec["journal"] = v
            elif k == "date":
                rec["published_date"] = v
            elif k == "eprint":
                rec["arxiv_id"] = v
            elif k == "author":
                rec["authors"] = [a.strip() for a in re.split(r"\s+and\s+", v) if a.strip()]
            elif k in ("title", "journal", "year", "doi", "pmid", "abstract", "status", "note"):
                rec[k] = v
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
            y, mo, da = [(art.findtext(f".//Article/Journal/JournalIssue/PubDate/{f}") or "").strip() for f in ("Year", "Month", "Day")]
            pub_str = "-".join(p for p in (y, mo, da) if p)
            if y and mo and not mo.isdigit():
                try:
                    mnum = dt.datetime.strptime(mo[:3], "%b").month
                    pub_str = f"{y}-{mnum:02d}-{int(da):02d}" if da.isdigit() else f"{y}-{mnum:02d}"
                except ValueError:
                    pub_str = y
            ptypes = [(pt.text or "").strip() for pt in art.findall(".//Article/PublicationTypeList/PublicationType") if (pt.text or "").strip()]
            pub_status = (art.findtext(".//PubmedData/PublicationStatus") or "").strip()
            doi = next((e.text.strip() for e in art.findall(".//Article/ELocationID") if e.attrib.get("EIdType", "").lower() == "doi" and e.text), "") or next((a.text.strip() for a in art.findall(".//PubmedData/ArticleIdList/ArticleId") if a.attrib.get("IdType", "").lower() == "doi" and a.text), "")
            authors = [f"{ln}, {fn}".strip(", ") for au in art.findall(".//Article/AuthorList/Author") if (ln := (au.findtext("LastName") or "").strip()) for fn in [(au.findtext("ForeName") or "").strip()]]
            recs.append({"id": pmid or f"PM-{len(recs) + 1}", "pmid": pmid, "doi": doi, "title": (art.findtext(".//Article/ArticleTitle") or "").strip(), "journal": (art.findtext(".//Article/Journal/Title") or "").strip(), "published_date": pub_str, "authors": authors, "abstract": " ".join((el.text or "").strip() for el in art.findall(".//Article/Abstract/AbstractText") if (el.text or "").strip()), "publication_type": "; ".join(ptypes), "publication_status": pub_status, "source_db": "pubmed_local", "retracted": any("retract" in p.lower() for p in ptypes) or ("retract" in pub_status.lower())})
        return recs, None
    if tag.endswith("feed") and "atom" in tag:
        ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
        return [{"id": (eid := (e.findtext("atom:id", default="", namespaces=ns) or "").strip()), "arxiv_id": eid.split("/abs/")[-1] if "/abs/" in eid else eid, "doi": (e.findtext("arxiv:doi", default="", namespaces=ns) or "").strip(), "title": WS_RE.sub(" ", (e.findtext("atom:title", default="", namespaces=ns) or "")).strip(), "published_date": (e.findtext("atom:published", default="", namespaces=ns) or "").strip(), "indexed_date": (e.findtext("atom:updated", default="", namespaces=ns) or "").strip(), "authors": [(au.findtext("atom:name", default="", namespaces=ns) or "").strip() for au in e.findall("atom:author", ns) if (au.findtext("atom:name", default="", namespaces=ns) or "").strip()], "abstract": WS_RE.sub(" ", (e.findtext("atom:summary", default="", namespaces=ns) or "")).strip(), "journal": "arXiv", "publication_type": "preprint", "source_db": "arxiv_local"} for e in root.findall("atom:entry", ns)], None
    return [], None


def _is_degraded(obj: dict[str, Any]) -> bool:
    deg = str(obj.get("degradation_status") or obj.get("status") or "").strip().lower()
    return bool(obj.get("error") or obj.get("status_code") in (429, 500, 502, 503, 504) or deg in DEGRADED_STATES or obj.get("truncated") is True)


def extract_records_from_payload(payload: Any, default_source_db: str = "") -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records, errors = [], []
    if isinstance(payload, list):
        for it in payload:
            if isinstance(it, dict):
                (errors if _is_degraded(it) else records).append({**it, "source_db": it.get("source_db") or default_source_db} if (default_source_db and not _is_degraded(it)) else it)
    elif isinstance(payload, dict):
        if _is_degraded(payload):
            errors.append(payload)
        if isinstance(payload.get("message"), dict) and isinstance(payload["message"].get("items"), list):
            records.extend({**x, "source_db": x.get("source_db") or default_source_db or "crossref_local"} for x in payload["message"]["items"] if isinstance(x, dict))
        if isinstance(payload.get("resultList"), dict) and isinstance(payload["resultList"].get("result"), list):
            records.extend({**x, "source_db": x.get("source_db") or default_source_db or "europepmc_local"} for x in payload["resultList"]["result"] if isinstance(x, dict))
        sdb = str(payload.get("source_db") or default_source_db or "")
        for key in ("records", "items", "results", "entries", "articles", "papers"):
            if isinstance(payload.get(key), list):
                records.extend(({**x, "source_db": x.get("source_db") or sdb} if sdb else x) for x in payload[key] if isinstance(x, dict))
    return records, errors


def _is_preprint_doi(doi: str) -> bool:
    return any(doi.startswith(p) for p in PREPRINT_DOIS) or "pre" in doi.split("/")[-1]


def same_paper(a: dict[str, Any], b: dict[str, Any], fuzzy_thresh: float = 0.88) -> tuple[bool, str, bool]:
    """Return (is_same, match_tier, is_id_collision) with homonym & differing-DOI protection."""
    for k, tier in (("doi", "exact_doi"), ("arxiv_base", "exact_arxiv_base"), ("pmid", "exact_pmid"), ("pmcid", "exact_pmcid")):
        if a[k] and b[k] and a[k] == b[k]:
            return (False, tier, True) if (a["norm_title"] and b["norm_title"] and title_jaccard(a["title"], b["title"]) < 0.50) else (True, tier, False)
    if a["pmid"] and b["pmid"] and a["pmid"] != b["pmid"]:
        return False, "", False
    if a["doi"] and b["doi"] and a["doi"] != b["doi"]:
        if not (a["publication_stage"] == "preprint" or b["publication_stage"] == "preprint" or _is_preprint_doi(a["doi"]) or _is_preprint_doi(b["doi"])):
            return False, "", False
    if a["norm_title"] and b["norm_title"] and authors_compatible(a, b):
        if a["norm_title"] == b["norm_title"]:
            return True, "exact_title_author", False
        if title_jaccard(a["title"], b["title"]) >= fuzzy_thresh:
            return True, "fuzzy_title_author", False
    return False, "", False


def _extract_topic_keywords(case_data: dict[str, Any], sub_cfg: dict[str, Any]) -> list[str]:
    kws: list[str] = []
    for src in (sub_cfg.get("topics"), sub_cfg.get("keywords"), case_data.get("topics"), case_data.get("keywords")):
        if isinstance(src, list):
            kws.extend(str(x).strip().lower() for x in src if str(x).strip())
        elif isinstance(src, str) and src.strip():
            kws.extend(p.strip().lower() for p in re.split(r"[,;]", src) if p.strip())
    if isinstance(qp := case_data.get("query_plan"), dict) and isinstance(qp.get("concepts"), list):
        kws.extend(str(x).strip().lower() for x in qp["concepts"] if str(x).strip())
    return list(dict.fromkeys(kws))


def _load_inputs(input_dir: Path, allow_recursive: bool, explicit_case: str) -> tuple[dict[str, Any], list[dict[str, Any]], list[tuple[dict[str, Any], str]], list[dict[str, Any]], set[str], dict[str, Any]]:
    case_path = Path(explicit_case) if (explicit_case and Path(explicit_case).is_file()) else (input_dir / "case.json")
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    sub_cfg = case_data.get("subscription") or case_data.get("subscription_config") or {}
    delivered = {str(k).strip() for src in (case_data.get("delivered_alert_keys"), sub_cfg.get("delivered_alert_keys")) if isinstance(src, list) for k in src if str(k).strip()}

    prior_raw: list[dict[str, Any]] = []
    for k in ("prior_snapshot", "previous_snapshot", "baseline_records", "seen_items"):
        val = case_data.get(k)
        prior_raw.extend(x for x in val if isinstance(x, dict)) if isinstance(val, list) else (prior_raw.extend(extract_records_from_payload(val)[0]) if isinstance(val, dict) else None)

    current_raw: list[tuple[dict[str, Any], str]] = []
    retry_ledger: list[dict[str, Any]] = []
    for k in ("current_batch", "current_records", "candidates", "feed_results"):
        if isinstance(val := case_data.get(k), (list, dict)):
            recs, errs = extract_records_from_payload(val)
            current_raw.extend((x, "query_feed") for x in recs)
            retry_ledger.extend({"source": k, "detail": e} for e in errs)
    for rnd in case_data.get("search_rounds", []) or []:
        if isinstance(rnd, dict):
            if _is_degraded(rnd):
                retry_ledger.append({"source": rnd.get("round_id", "round"), "detail": rnd})
            current_raw.extend(({**x, "source_db": x.get("source_db") or rnd.get("source_db", "search_round")}, "query_feed") for x in (rnd.get("results") or []) if isinstance(x, dict))
    for imp in case_data.get("incremental_import_states", []) or []:
        if isinstance(imp, dict):
            current_raw.extend(({**x, "source_db": x.get("source_db") or imp.get("source_db", "organizer_local_import")}, "organizer_local_import") for x in (imp.get("records") or []) if isinstance(x, dict))

    inventory: dict[str, Any] = {k: [] for k in ("json_files", "jsonl_files", "bib_files", "ris_files", "xml_files", "csv_tsv_files", "pdf_files")}
    for p in (sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.parts) or p.name in (case_path.name, "task.md"):
            continue
        rel, suf = p.relative_to(input_dir).as_posix(), p.suffix.lower()
        if suf == ".json":
            inventory["json_files"].append(rel)
            try:
                pay = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(pay, dict) and isinstance(pay.get("delivered_alert_keys"), list):
                    delivered.update(str(k).strip() for k in pay["delivered_alert_keys"] if str(k).strip())
                r, errs = extract_records_from_payload(pay, default_source_db=p.stem)
                if any(tok in rel.lower() for tok in ("prior", "baseline", "snapshot_prev")):
                    prior_raw.extend(r)
                else:
                    ch = "organizer_local_import" if "import" in rel.lower() else "query_feed"
                    current_raw.extend(({**x, "source_file": x.get("source_file") or rel}, ch) for x in r)
                    retry_ledger.extend({"source": rel, "detail": e} for e in errs)
            except (OSError, json.JSONDecodeError) as exc:
                retry_ledger.append({"source": rel, "detail": str(exc)})
        elif suf in (".jsonl", ".ndjson"):
            inventory["jsonl_files"].append(rel)
            for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.strip():
                    try:
                        if isinstance(obj := json.loads(ln), dict):
                            current_raw.append(({**obj, "source_db": obj.get("source_db") or p.stem, "source_file": obj.get("source_file") or rel}, "query_feed"))
                    except json.JSONDecodeError as exc:
                        retry_ledger.append({"source": rel, "detail": str(exc)})
        elif suf in (".bib", ".ris"):
            inventory["bib_files" if suf == ".bib" else "ris_files"].append(rel)
            current_raw.extend(({**rec, "source_file": rel}, "query_feed") for rec in (parse_bib_records(p) if suf == ".bib" else parse_ris_records(p)))
        elif suf == ".xml":
            inventory["xml_files"].append(rel)
            xml_recs, xml_err = parse_xml_records(p)
            if xml_err:
                retry_ledger.append({"source": rel, "detail": f"XML parse error: {xml_err}"})
            current_raw.extend(({**rec, "source_file": rel}, "query_feed") for rec in xml_recs)
        elif suf in (".csv", ".tsv"):
            inventory["csv_tsv_files"].append(rel)
            with p.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
                current_raw.extend(({**dict(row), "source_db": row.get("source_db") or p.stem, "source_file": rel}, "query_feed") for row in csv.DictReader(fh, delimiter="\t" if suf == ".tsv" else ","))
        elif suf == ".pdf":
            inventory["pdf_files"].append(extract_pdf_snippet(p))
    return case_data, prior_raw, current_raw, retry_ledger, delivered, inventory


def _classify_novel(cur: dict[str, Any], ckey: str, win_start: dt.date | None, win_end: dt.date | None, grace: int, default_tz: dt.tzinfo, guards: list[dict[str, Any]], uncs: list[dict[str, Any]]) -> tuple[str, str, str]:
    if win_start is None:
        return "new_discovery", "new_since_last_run", "Unseen in prior_snapshot (no explicit window_start bound supplied)."
    pub_d, idx_d = parse_date(cur["published_date"], default_tz), parse_date(cur["indexed_date"], default_tz)
    grace_start = win_start - dt.timedelta(days=grace)
    if pub_d is not None:
        if pub_d >= grace_start and (win_end is None or pub_d <= win_end):
            return "new_discovery", "new_since_last_run", f"Unseen in prior_snapshot; published_date {pub_d.isoformat()} within window."
        if pub_d < grace_start and idx_d is not None and idx_d >= win_start and (win_end is None or idx_d <= win_end):
            reason = f"published_date {pub_d.isoformat()} predates window_start {win_start.isoformat()}, while indexed_date {idx_d.isoformat()} falls in window."
            guards.append({"record_id": cur["record_id"], "canonical_key": ckey, "guard_type": "backfill_without_novelty", "reason": reason})
            return "delayed_ingest_backfill", "delayed_ingest_backfill", reason
        return "old_literature_noise", "old_literature_noise", f"published_date {pub_d.isoformat()} outside window."
    if idx_d is not None:
        if idx_d >= win_start and (win_end is None or idx_d <= win_end):
            uncs.append({"issue_type": "missing_published_date", "description": f"Record {cur['record_id']} lacks published_date; classified via indexed_date.", "manual_review_target": f"record:{cur['record_id']}"})
            return "new_discovery", "new_since_last_run", f"Unseen in prior_snapshot; indexed_date {idx_d.isoformat()} in window (published_date missing)."
        return "old_literature_noise", "stale_unverified", f"indexed_date {idx_d.isoformat()} outside window with missing published_date."
    uncs.append({"issue_type": "missing_dates", "description": f"Record {cur['record_id']} lacks both published_date and indexed_date.", "manual_review_target": f"record:{cur['record_id']}"})
    return "unclassified_or_error", "stale_unverified", "Both published_date and indexed_date missing; cannot verify window membership."


def analyze_directory(input_dir: Path, allow_recursive: bool = True, explicit_case: str = "", lookback_grace_days: int = 2) -> dict[str, Any]:
    case_data, prior_raw, current_raw, retry_ledger, delivered, inventory = _load_inputs(input_dir, allow_recursive, explicit_case)
    case_id = str(case_data.get("case_id") or "UNKNOWN_CASE")
    sub_cfg = case_data.get("subscription") or case_data.get("subscription_config") or {}
    sub_id = str(sub_cfg.get("subscription_id") or case_data.get("subscription_id") or "SUB-DEFAULT")
    win_id = str(sub_cfg.get("window_id") or case_data.get("window_id") or "W-CURRENT")
    tz_name = str(sub_cfg.get("timezone") or case_data.get("timezone") or "UTC")
    default_tz = tz_from_name(tz_name)
    win_start = parse_date(sub_cfg.get("window_start") or case_data.get("window_start"), default_tz)
    win_end = parse_date(sub_cfg.get("window_end") or case_data.get("window_end"), default_tz)
    grace = int(sub_cfg.get("lookback_grace_days", lookback_grace_days))
    topic_kws = _extract_topic_keywords(case_data, sub_cfg)

    prior_items = [extract_record(r, i + 1, "prior_snapshot", default_tz) for i, r in enumerate(prior_raw)]
    current_items = [extract_record(r, i + 1, ch, default_tz) for i, (r, ch) in enumerate(current_raw)]

    clusters, uncertainties, seen_cols, colliding_indices = [], [], set(), set()
    for i, item in enumerate(current_items):
        placed = False
        for cl in clusters:
            ok, tier, is_col = same_paper(item, current_items[cl[0]])
            if is_col:
                colliding_indices.add(i)
                pair = tuple(sorted((item["record_id"], current_items[cl[0]]["record_id"])))
                if pair not in seen_cols:
                    seen_cols.add(pair)
                    uncertainties.append({"issue_type": "identifier_conflict", "description": f"Identifier collision ({tier}) between {item['record_id']} and {current_items[cl[0]]['record_id']} with divergent titles; kept separate.", "manual_review_target": f"record:{item['record_id']}"})
            elif ok:
                cl.append(i)
                placed = True
                break
        if not placed:
            clusters.append([i])

    ordered_indices = [idx for cl in clusters for idx in sorted(cl, key=lambda i: (STAGE_RANK.get(current_items[i]["publication_stage"], 0), 1 if current_items[i]["doi"] else 0, current_items[i]["arxiv_ver"]), reverse=True)]
    counts = {k: 0 for k in ("raw_current_records", "unique_canonical_items", "new_discovery", "version_update", "retraction_or_erratum", "delayed_ingest_backfill", "old_literature_noise", "duplicate_suppressed", "unclassified_or_error")}
    counts["raw_current_records"] = len(current_items)
    freshness = {k: 0 for k in ("published", "online_first", "preprint", "new_since_last_run", "superseded_preprint", "stale_unverified")}

    seen_in_batch, tracked_items, alerts, superseded_preprints, version_chains, guards, ranked = [], [], [], [], [], [], []
    matched_prior_ids: set[str] = set()
    for idx in ordered_indices:
        cur = current_items[idx]
        batch_dup_of, batch_tier = next(((prev, t) for prev in seen_in_batch for ok, t, _ in [same_paper(cur, prev)] if ok), (None, ""))
        if batch_dup_of is not None:
            is_sup = (cur["publication_stage"] == "preprint" and batch_dup_of["publication_stage"] in ("published", "online_first")) or (cur["arxiv_ver"] and batch_dup_of["arxiv_ver"] and cur["arxiv_ver"] < batch_dup_of["arxiv_ver"])
            uclass, cutoff_tag = "duplicate_suppressed", ("superseded_preprint" if is_sup else "duplicate_suppressed")
            canonical_key = batch_dup_of["canonical_key"]
            if is_sup:
                reason = f"Preprint {cur['record_id']} superseded in-batch by {batch_dup_of['publication_stage']} {canonical_key} ({batch_tier})."
                superseded_preprints.append({"preprint_record_id": cur["record_id"], "preprint_key": cur["canonical_key"], "superseded_by_key": canonical_key, "superseded_by_stage": batch_dup_of["publication_stage"], "match_basis": batch_tier})
                version_chains.append({"canonical_key": canonical_key, "from_stage": cur["publication_stage"], "to_stage": batch_dup_of["publication_stage"], "preprint_id": cur["arxiv_base"] or cur["record_id"], "published_doi": batch_dup_of["doi"]})
            else:
                reason = f"Cross-source duplicate of {canonical_key} ({batch_tier})."
        else:
            seen_in_batch.append(cur)
            canonical_key = f"{cur['canonical_key']}#conflict:{cur['record_id']}" if idx in colliding_indices else cur["canonical_key"]
            prior_match, prior_tier = None, ""
            for p in prior_items:
                ok, tier, is_col = same_paper(cur, p)
                if is_col:
                    uncertainties.append({"issue_type": "identifier_conflict", "description": f"Prior snapshot ID collision ({tier}) with {cur['record_id']}; kept separate.", "manual_review_target": f"record:{cur['record_id']}"})
                elif ok:
                    prior_match, prior_tier = p, tier
                    matched_prior_ids.add(p["record_id"])
                    break
            pub_d, idx_d = parse_date(cur["published_date"], default_tz), parse_date(cur["indexed_date"], default_tz)
            if cur["retracted_or_erratum"]:
                uclass, cutoff_tag, reason = "retraction_or_erratum", "retraction_or_erratum_alert", "Record flagged retracted/withdrawn/erratum."
                if win_start is not None and ((pub_d and pub_d >= win_start) or (idx_d and idx_d >= win_start)):
                    guards.append({"record_id": cur["record_id"], "canonical_key": canonical_key, "guard_type": "retracted_masquerade", "reason": "Retracted/erratum record carried recent date in window; blocked from new_discovery."})
            elif cur["is_reissued"] or (win_start is not None and cur["original_publication_year"] is not None and cur["original_publication_year"] < win_start.year - 1):
                in_idx = idx_d is not None and win_start is not None and idx_d >= win_start and (win_end is None or idx_d <= win_end)
                uclass = cutoff_tag = ("delayed_ingest_backfill" if in_idx else "old_literature_noise")
                reason = f"Reissued/republished older work (orig_year={cur['original_publication_year']}); guarded against false freshness."
                guards.append({"record_id": cur["record_id"], "canonical_key": canonical_key, "guard_type": "reissued_old_work", "reason": reason})
            elif prior_match is not None:
                upgraded = (prior_match["publication_stage"] == "preprint" and cur["publication_stage"] in ("published", "online_first")) or (prior_match["publication_stage"] == "online_first" and cur["publication_stage"] == "published") or (cur["arxiv_ver"] and prior_match["arxiv_ver"] and cur["arxiv_ver"] != prior_match["arxiv_ver"]) or (bool(cur["doi"]) and not prior_match["doi"])
                canonical_key = cur["canonical_key"] = prior_match["canonical_key"]
                if upgraded:
                    uclass, cutoff_tag = "version_update", "new_since_last_run"
                    reason = f"Matched prior {canonical_key} ({prior_tier}); stage {prior_match['publication_stage']}->{cur['publication_stage']}."
                    if prior_match["publication_stage"] == "preprint":
                        superseded_preprints.append({"preprint_record_id": prior_match["record_id"], "preprint_key": canonical_key, "superseded_by_key": f"doi:{cur['doi']}" if cur["doi"] else canonical_key, "superseded_by_stage": cur["publication_stage"], "match_basis": prior_tier})
                        version_chains.append({"canonical_key": canonical_key, "from_stage": prior_match["publication_stage"], "to_stage": cur["publication_stage"], "preprint_id": prior_match["arxiv_base"] or prior_match["record_id"], "published_doi": cur["doi"]})
                else:
                    uclass, cutoff_tag, reason = "duplicate_suppressed", "duplicate_suppressed", f"Already present in prior_snapshot ({canonical_key}, {prior_tier}) with no version upgrade."
            else:
                uclass, cutoff_tag, reason = _classify_novel(cur, canonical_key, win_start, win_end, grace, default_tz, guards, uncertainties)

        counts[uclass] += 1
        if cur["publication_stage"] in ("published", "online_first", "preprint"):
            freshness[cur["publication_stage"]] += 1
        if cutoff_tag in ("new_since_last_run", "superseded_preprint", "stale_unverified"):
            freshness[cutoff_tag] += 1

        bmap = {"new_discovery": "new_since_snapshot", "version_update": "updated_or_superseded", "retraction_or_erratum": "retracted_or_corrected"}
        snap_bucket = "updated_or_superseded" if cutoff_tag == "superseded_preprint" else bmap.get(uclass, "carryover" if uclass == "duplicate_suppressed" else ("unverified" if uclass == "unclassified_or_error" else "backfill_or_noise"))
        emit_alert = uclass in ("new_discovery", "version_update", "retraction_or_erratum")
        kw_hits = [kw for kw in topic_kws if kw in f"{cur['title']} {cur['abstract']}".lower()]
        kw_rel = round(len(kw_hits) / len(topic_kws), 3) if topic_kws else 0.0
        cite_vel = round(cur["citation_count"] / max((max(30, ((win_end or dt.date.today()) - pd_v).days) if (pd_v := parse_date(cur["published_date"], default_tz)) else 30) / 30.0, 1.0), 3) if cur["citation_count"] is not None else None
        recency_w = max(0.2, min(1.0, 1.0 - max(0, (win_end - pd_v).days) / (max(1, (win_end - win_start).days) * 2.0))) if (win_start and win_end and cur["published_date"] and (pd_v := parse_date(cur["published_date"], default_tz))) else 1.0
        rank_score = round(0.45 * VENUE_WEIGHT.get(cur["publication_stage"], 0.5) + 0.30 * (kw_rel if topic_kws else 0.5) + 0.15 * recency_w + min(0.2, (cite_vel or 0.0) * 0.02), 4)

        tracked_items.append({
            "record_id": cur["record_id"], "canonical_key": canonical_key, "title": cur["title"], "doi": cur["doi"], "arxiv_base": cur["arxiv_base"],
            "arxiv_ver": cur["arxiv_ver"], "published_date": cur["published_date"], "indexed_date": cur["indexed_date"], "venue": cur["venue"],
            "publication_stage": cur["publication_stage"], "source_db": cur["source_db"], "source_channel": cur["source_channel"], "source_file": cur["source_file"],
            "update_class": uclass, "snapshot_bucket": snap_bucket, "cutoff_delta_tag": cutoff_tag, "classification_reason": reason,
            "keyword_hits": kw_hits, "citation_count": cur["citation_count"], "citation_velocity_per_month": cite_vel, "freshness_rank_score": rank_score, "alert_emitted": emit_alert,
        })
        if emit_alert:
            ikey = hashlib.sha256(f"{sub_id}|{win_id}|{canonical_key}|{uclass}".encode("utf-8")).hexdigest()[:16]
            alerts.append({"canonical_key": canonical_key, "record_id": cur["record_id"], "title": cur["title"], "update_class": uclass, "cutoff_delta_tag": cutoff_tag, "publication_stage": cur["publication_stage"], "priority": "critical" if uclass == "retraction_or_erratum" else ("high" if uclass == "new_discovery" else "medium"), "source_channel": cur["source_channel"], "idempotency_key": ikey, "already_notified": ikey in delivered})
            if uclass in ("new_discovery", "version_update"):
                ranked.append({"canonical_key": canonical_key, "record_id": cur["record_id"], "title": cur["title"], "venue": cur["venue"], "publication_stage": cur["publication_stage"], "update_class": uclass, "keyword_relevance": kw_rel, "keyword_hits": kw_hits, "citation_count": cur["citation_count"], "citation_velocity_per_month": cite_vel, "freshness_rank_score": rank_score})
        if uclass == "retraction_or_erratum":
            uncertainties.append({"issue_type": "retraction_alert", "description": f"{cur['record_id']} ({canonical_key}) flagged as retraction/erratum.", "manual_review_target": f"canonical:{canonical_key}"})

    ranked.sort(key=lambda r: (r["freshness_rank_score"], r.get("citation_velocity_per_month") or 0.0), reverse=True)
    for r_idx, r_item in enumerate(ranked, start=1):
        r_item["rank"] = r_idx

    topic_velocity = [{"keyword": kw, "prior_hits": sum(1 for p in prior_items if kw in f"{p['title']} {p['abstract']}".lower()), "current_actionable_hits": (cc := sum(1 for t in tracked_items if t["update_class"] in ("new_discovery", "version_update") and kw in t["keyword_hits"])), "net_delta": cc} for kw in topic_kws]
    counts["unique_canonical_items"] = len({x["canonical_key"] for x in tracked_items})
    if retry_ledger:
        uncertainties.append({"issue_type": "source_fetch_errors", "description": f"Observed {len(retry_ledger)} upstream fetch/rate-limit/parse error(s).", "manual_review_target": "retry_ledger"})

    unmatched_prior = [p["canonical_key"] for p in prior_items if p["record_id"] not in matched_prior_ids]
    snapshot_diff = {
        "new_since_snapshot": [x["canonical_key"] for x in tracked_items if x["snapshot_bucket"] == "new_since_snapshot"],
        "updated_or_superseded": list(dict.fromkeys(x["canonical_key"] for x in tracked_items if x["snapshot_bucket"] == "updated_or_superseded")),
        "retracted_or_corrected": [x["canonical_key"] for x in tracked_items if x["snapshot_bucket"] == "retracted_or_corrected"],
        "carryover": list(dict.fromkeys([*(x["canonical_key"] for x in tracked_items if x["snapshot_bucket"] == "carryover"), *unmatched_prior])),
    }
    monitoring_digest = {
        "total_actionable_alerts": len(alerts), "new_alerts_to_send": sum(1 for a in alerts if not a["already_notified"]),
        "suppressed_already_notified": sum(1 for a in alerts if a["already_notified"]), "suppressed_duplicates_count": counts["duplicate_suppressed"],
        "superseded_preprints_count": len(superseded_preprints), "false_freshness_blocked_count": len(guards),
        "stale_unverified_count": freshness["stale_unverified"], "query_feed_actionable_count": sum(1 for a in alerts if a["source_channel"] == "query_feed"),
        "organizer_local_import_count": sum(1 for t in tracked_items if t["source_channel"] == "organizer_local_import"), "top_ranked_keys": [r["canonical_key"] for r in ranked[:3]],
    }
    has_blocking = bool(retry_ledger) or counts["retraction_or_erratum"] > 0 or counts["unclassified_or_error"] > 0 or any(u.get("issue_type") in ("identifier_conflict", "missing_dates", "missing_published_date", "source_fetch_errors", "retraction_alert") for u in uncertainties)
    return {
        "case_id": case_id, "status": "partial" if has_blocking else "success", "output_contract": case_data.get("output_contract", {}),
        "subscription_summary": {"subscription_id": sub_id, "window_id": win_id, "window_start": win_start.isoformat() if win_start else None, "window_end": win_end.isoformat() if win_end else None, "timezone": tz_name, "prior_snapshot_count": len(prior_items), "topic_keywords": topic_kws},
        "delta_counts": counts, "snapshot_diff": snapshot_diff, "freshness_breakdown": freshness, "tracked_items": tracked_items,
        "ranked_discoveries": ranked, "topic_velocity": topic_velocity, "superseded_preprints": superseded_preprints, "version_chains": version_chains,
        "false_freshness_guards": guards, "alerts": alerts, "monitoring_digest": monitoring_digest, "retry_ledger": retry_ledger, "uncertainties": uncertainties,
        "inventory": inventory, "boundary_disclosure": {"live_remote_coverage": "not_checked_offline", "incremental_import_separated": True, "cutoff_window_enforced": win_start is not None, "feed_degradation_count": len(retry_ledger)},
    }


def emit_result_json(res: dict[str, Any], out_dir: Path, out_result: str = "") -> Path:
    tracked = res.get("tracked_items", [])
    evidence = [{"element_id": f"EV-{i + 1}", "source_document_id": str(t.get("source_file") or "case.json"), "locator": f"tracked_items[{i}]", "verbatim_excerpt": str(t["title"])} for i, t in enumerate(tracked[:3]) if t.get("title")] or [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "case_id", "verbatim_excerpt": str(res.get("case_id", "") or "local_snapshot")}]
    result_keys = ("subscription_summary", "delta_counts", "snapshot_diff", "freshness_breakdown", "tracked_items", "ranked_discoveries", "topic_velocity", "superseded_preprints", "version_chains", "false_freshness_guards", "alerts", "monitoring_digest", "retry_ledger", "boundary_disclosure")
    payload = {"case_id": res["case_id"], "status": res["status"], "status_reason": f"Tracked {res['delta_counts']['raw_current_records']} records ({res['delta_counts']['unique_canonical_items']} canonical); live remote coverage not checked offline.", "result": {k: res[k] for k in result_keys}, "evidence": evidence, "uncertainties": res["uncertainties"]}
    target = Path(out_result) if out_result else (out_dir / "result.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def render_markdown(data: dict[str, Any]) -> str:
    dc, md, ss = data["delta_counts"], data.get("monitoring_digest", {}), data["subscription_summary"]
    lines = [
        f"# Literature Discovery & Tracking Report (`{data['case_id']}`)", "",
        f"- **Subscription**: `{ss['subscription_id']}` | Window `{ss['window_id']}` (`{ss['window_start']}` .. `{ss['window_end']}` {ss['timezone']})",
        f"- **Prior**: {ss['prior_snapshot_count']} | **Raw**: {dc['raw_current_records']} | **Unique**: {dc['unique_canonical_items']}",
        f"- **Deltas**: new={dc['new_discovery']}, version={dc['version_update']}, retract={dc['retraction_or_erratum']}, backfill={dc['delayed_ingest_backfill']}, old={dc['old_literature_noise']}, dup={dc['duplicate_suppressed']}, unclass={dc['unclassified_or_error']}",
        f"- **Digest**: new_alerts={md.get('new_alerts_to_send', 0)}, superseded_preprints={md.get('superseded_preprints_count', 0)}, false_freshness_blocked={md.get('false_freshness_blocked_count', 0)}",
        "", "## Emitted Alerts",
    ]
    lines.extend([f"- `[{a['priority']}]` `{a['update_class']}` `{a['canonical_key']}` (`{a['idempotency_key']}`): {a['title']}" for a in data["alerts"]] or ["- None"])
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Analyze incremental literature discovery & tracking.")
    for opt in ("--input-dir", "--case-json", "--out", "--md-out", "--out-result", "--out-dir"):
        ap.add_argument(opt, default="")
    ap.add_argument("--emit-result", action="store_true")
    args = ap.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    res = analyze_directory(in_dir, allow_recursive=allow_rec, explicit_case=args.case_json)
    out_p = Path(args.out) if args.out else ((Path("/app/work") if Path("/app").exists() else Path.cwd() / "work") / "tracking_analysis.json")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    if args.emit_result or args.out_result:
        emit_result_json(res, Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else Path.cwd() / "output"), args.out_result)
    print(f"Wrote tracking analysis to {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
