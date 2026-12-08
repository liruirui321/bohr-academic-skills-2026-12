#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) multi-round academic search planner,
synonym/variant expander, cross-database deduplicator, I/E auditor, reference-graph
analyzer, and transparent facet ranker for challenge-a2909a72.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
ARXIV_VER_RE = re.compile(r"^(?:arxiv:)?(.+?)(v\d+)$", re.I)
ARXIV_PREFIX_RE = re.compile(r"^arxiv:", re.I)
EDITION_PREPRINT_RE = re.compile(
    r"(?:\[\s*(?:preprint|accepted\s+manuscript|arxiv(?:\s+preprint)?)\s*\]|"
    r"\(\s*(?:\d+(?:st|nd|rd|th)\s+ed\.?|revised(?:\s+edition)?|extended\s+version|preprint)\s*\)|"
    r"\b(?:arxiv\s+preprint|preprint\s+version|\d+(?:st|nd|rd|th)\s+edition)\b)",
    re.I,
)
ACRONYM_PAREN_RE = re.compile(r"^(.+?)\s*\(([A-Z][A-Z0-9-]{1,10})\)\s*$")
NON_ALNUM_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff\s]+")
WS_RE = re.compile(r"\s+")

DEFAULT_US_UK_PAIRS = [
    ("behaviour", "behavior"), ("colour", "color"), ("modelling", "modeling"),
    ("catalogue", "catalog"), ("analyse", "analyze"), ("catalyse", "catalyze"),
    ("vapour", "vapor"), ("fibre", "fiber"), ("optimisation", "optimization"),
    ("characterisation", "characterization"), ("stabilisation", "stabilization"),
]

LATEX_ACCENT_RULES = [
    (re.compile(r'\{\\?"([aouAOU])\}|\\?"([aouAOU])'), lambda m: (m.group(1) or m.group(2)) + "e"),
    (re.compile(r"\{\\?['`^~]([aeiouynANOIUY])\}|\\?['`^~]([aeiouynANOIUY])"), lambda m: m.group(1) or m.group(2)),
    (re.compile(r"\{\\ss\}|\\ss\b"), lambda _m: "ss"),
    (re.compile(r"\{\\c\{([cC])\}\}|\\c\{([cC])\}"), lambda m: m.group(1) or m.group(2)),
    (re.compile(r"\{\\([oOlL])\}|\\([oOlL])\b"), lambda m: m.group(1) or m.group(2)),
    (re.compile(r"\{\\aa\}|\\aa\b"), lambda _m: "a"),
    (re.compile(r"\{\\AA\}|\\AA\b"), lambda _m: "A"),
]

GERMAN_TRANSLIT_MAP = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})
LANG_MAP = {
    "english": "en", "eng": "en", "en-us": "en", "en-gb": "en",
    "chinese": "zh", "chi": "zh", "zho": "zh", "zh-cn": "zh",
    "german": "de", "ger": "de", "deu": "de", "french": "fr", "fre": "fr", "fra": "fr",
    "japanese": "ja", "jpn": "ja", "spanish": "es", "spa": "es",
}
CLUSTER_SHARED_FIELDS = (
    "canonical_key", "title", "norm_title", "doi", "pmid", "pmcid",
    "arxiv_id", "year", "venue", "language", "doc_type",
)


def read_text_safe(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def resolve_input_dir(explicit: str | None) -> Path:
    if explicit and Path(explicit).exists():
        return Path(explicit)
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir() and any(cand.iterdir()):
            return cand
    return Path.cwd() if (Path.cwd() / "case.json").exists() else (Path(explicit) if explicit else Path.cwd() / "__no_input__")


def fold_ascii(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))

def decode_latex_accents(text: str) -> str:
    s = text or ""
    for pat, repl in LATEX_ACCENT_RULES:
        s = pat.sub(repl, s)
    return s

def surname_translit_key(surname: str) -> str:
    s = decode_latex_accents(surname).translate(GERMAN_TRANSLIT_MAP)
    return norm_title(fold_ascii(s)).replace("ae", "a").replace("oe", "o").replace("ue", "u")

def surnames_compatible(s1: str, s2: str) -> bool:
    return not s1 or not s2 or s1 == s2 or surname_translit_key(s1) == surname_translit_key(s2)

def norm_doi(val: Any) -> str:
    s = DOI_PREFIX_RE.sub("", str(val or "").strip()).lower().strip()
    return s if "/" in s else ""

def norm_id(val: Any) -> str:
    return re.sub(r"\s+", "", str(val)).upper().strip() if val is not None else ""

def parse_arxiv(val: Any) -> str:
    if not val:
        return ""
    s = ARXIV_PREFIX_RE.sub("", str(val).strip())
    m = ARXIV_VER_RE.match(s)
    return (m.group(1) if m else s).lower()

def norm_title(val: Any) -> str:
    return WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", fold_ascii(str(val)).lower())).strip() if val else ""

def norm_title_base(val: Any) -> str:
    return norm_title(EDITION_PREPRINT_RE.sub(" ", str(val))) if val else ""

def title_jaccard(t1: str, t2: str) -> float:
    s1, s2 = set(norm_title_base(t1).split()), set(norm_title_base(t2).split())
    return (len(s1 & s2) / len(s1 | s2)) if s1 and s2 else 0.0


def first_author_surname(authors: Any) -> str:
    if not authors:
        return ""
    if isinstance(authors, list) and authors:
        first = authors[0]
        if isinstance(first, dict):
            fam = str(first.get("family") or first.get("last") or first.get("lastName") or first.get("surname") or "")
            if fam:
                return norm_title(decode_latex_accents(fam))
            name = str(first.get("fullName") or first.get("name") or "")
        else:
            name = str(first)
    else:
        name = re.split(r"\s*;\s*|\s+and\s+", str(authors), maxsplit=1)[0]
    name = decode_latex_accents(name).strip()
    if not name:
        return ""
    if "," in name:
        return norm_title(name.split(",", 1)[0])
    parts = [p for p in norm_title(name).split() if p]
    if not parts:
        return ""
    return parts[0] if len(parts) >= 2 and all(len(p) <= 2 for p in parts[1:]) and len(parts[0]) > 2 else parts[-1]


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, dict) and "date-parts" in val:
        parts = val.get("date-parts", [[]])[0]
        try:
            return int(parts[0]) if parts else None
        except (ValueError, TypeError):
            return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def norm_language(val: Any) -> str:
    s = str(val or "").strip().lower()
    return LANG_MAP.get(s, s[:2] if len(s) >= 2 and s[:2].isalpha() else s) if s else ""

def _first_of(raw: dict[str, Any], *keys: str) -> Any:
    return next((raw[k] for k in keys if raw.get(k) not in (None, "", [])), None)

def _as_str_list(val: Any) -> list[str]:
    items = [val] if isinstance(val, str) else (val if isinstance(val, list) else [])
    return [str(x).strip() for x in items if str(x).strip()]


def extract_pdf_snippet(pdf_path: Path, max_chars: int = 1200) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    text, method = "", "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                text, method = proc.stdout[:max_chars], "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {"path": str(pdf_path), "size_bytes": pdf_path.stat().st_size, "method": method, "snippet": text}


def extract_records_from_payload(payload: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records, errors, err_codes = [], [], (429, 500, 502, 503, 504)
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                (errors if item.get("error") or item.get("status_code") in err_codes else records).append(item)
    elif isinstance(payload, dict):
        if payload.get("error") or payload.get("status_code") in err_codes:
            errors.append(payload)
        for parent, child in (("message", "items"), ("resultList", "result")):
            sub = payload.get(parent)
            if isinstance(sub, dict) and isinstance(sub.get(child), list):
                records.extend(x for x in sub[child] if isinstance(x, dict))
        for key in ("records", "items", "results", "entries", "articles", "papers"):
            if isinstance(payload.get(key), list):
                records.extend(x for x in payload[key] if isinstance(x, dict))
    return records, errors


def parse_bibtex_records(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for m in re.finditer(r"@([a-zA-Z]+)\s*\{\s*([^,\s]+)\s*,", text):
        etype, citekey = m.group(1).lower(), m.group(2).strip()
        if etype in ("string", "preamble", "comment"):
            continue
        pos, depth = m.end(), 1
        while pos < len(text) and depth > 0:
            depth += 1 if text[pos] == "{" else (-1 if text[pos] == "}" else 0)
            pos += 1
        rec: dict[str, Any] = {"doc_type": etype, "citekey": citekey}
        for fm in re.finditer(r"([a-zA-Z_][a-zA-Z0-9_-]*)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d{4}))", text[m.end() : pos - 1], re.S):
            fv = (fm.group(2) or fm.group(3) or fm.group(4) or "").strip()
            rec[fm.group(1).lower()] = re.sub(r"[{}]", "", WS_RE.sub(" ", decode_latex_accents(fv)))
        if rec.get("title") or rec.get("doi"):
            records.append(rec)
    return records


def parse_ris_records(text: str) -> list[dict[str, Any]]:
    tag_map = {"TY": "doc_type", "TI": "title", "T1": "title", "AB": "abstract", "N2": "abstract", "PY": "year", "Y1": "year", "DO": "doi", "DI": "doi", "LA": "language"}
    records, cur, authors, kws = [], {}, [], []
    for line in text.splitlines() + ["ER  -"]:
        if not (m := re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line)):
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            if cur:
                if authors: cur["authors"] = authors
                if kws: cur["keywords"] = kws
                records.append(cur)
            cur, authors, kws = {}, [], []
        elif tag in tag_map: cur[tag_map[tag]] = val
        elif tag in ("AU", "A1"): authors.append(val)
        elif tag in ("JO", "JF", "T2"): cur.setdefault("journal", val)
        elif tag == "KW": kws.append(val)
    return records


def parse_xml_records(text: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    records: list[dict[str, Any]] = []
    for node in root.findall(".//PubmedArticle") + root.findall(".//result") + root.findall(".//article"):
        title = (node.findtext(".//ArticleTitle") or node.findtext(".//title") or "").strip()
        abstract = " ".join((el.text or "").strip() for el in node.findall(".//AbstractText")) or (node.findtext(".//abstractText") or "")
        pmid = (node.findtext(".//MedlineCitation/PMID") or node.findtext(".//pmid") or "").strip()
        doi = next((aid.text.strip() for aid in node.findall(".//ArticleId") if aid.attrib.get("IdType") == "doi" and aid.text), "") or (node.findtext(".//doi") or "").strip()
        authors = [f"{au.findtext('LastName')}, {(au.findtext('ForeName') or au.findtext('Initials') or '')}".strip(", ") for au in node.findall(".//Author") if au.findtext("LastName")]
        if not authors and node.findtext(".//authorString"):
            authors = [node.findtext(".//authorString") or ""]
        if title or doi or pmid:
            records.append({
                "title": title, "abstract": abstract.strip(), "pmid": pmid,
                "pmcid": (node.findtext(".//pmcid") or "").strip(), "doi": doi,
                "year": (node.findtext(".//JournalIssue/PubDate/Year") or node.findtext(".//pubYear") or "").strip(),
                "journal": (node.findtext(".//Journal/Title") or node.findtext(".//journalTitle") or "").strip(),
                "language": (node.findtext(".//Language") or node.findtext(".//language") or "").strip(),
                "authors": authors,
            })
    return records


def _build_canonical_key(rec: dict[str, Any]) -> str:
    for prefix, field in (("doi", "doi"), ("pmid", "pmid"), ("pmcid", "pmcid"), ("arxiv", "arxiv_id")):
        if rec[field]:
            return f"{prefix}:{rec[field]}"
    return f"tay:{rec['norm_title_base']}|{rec['first_author_surname']}|{rec['year'] or 'unk'}"


def normalize_hit(raw: dict[str, Any], idx: int, source_db: str, round_id: str, channel: str, locator: str) -> dict[str, Any]:
    t_raw = _first_of(raw, "title", "paper_title", "article_title", "TI", "T1") or ""
    title = str(t_raw[0] if isinstance(t_raw, list) and t_raw else ("" if isinstance(t_raw, list) else t_raw)).strip()
    kw_raw = _first_of(raw, "keywords", "KW") or []
    venue = _first_of(raw, "journal", "venue", "container-title", "journal_title", "booktitle", "source") or ""
    if isinstance(venue, list):
        venue = str(venue[0]) if venue else ""
    elif isinstance(venue, dict):
        venue = str(venue.get("title") or venue.get("name") or "")
    refs = _first_of(raw, "references", "reference", "cites") or []
    rec = {
        "hit_index": idx, "title": title, "norm_title": norm_title(title), "norm_title_base": norm_title_base(title),
        "abstract": str(_first_of(raw, "abstract", "abstractText", "summary", "AB") or "").strip(),
        "keywords": " ".join(str(x) for x in kw_raw) if isinstance(kw_raw, list) else str(kw_raw),
        "doi": norm_doi(_first_of(raw, "doi", "DOI", "DO", "DI")),
        "pmid": norm_id(_first_of(raw, "pmid", "PMID", "pubmed_id")),
        "pmcid": norm_id(_first_of(raw, "pmcid", "PMCID", "pmc_id")),
        "arxiv_id": parse_arxiv(_first_of(raw, "arxiv_id", "arxiv", "eprint")),
        "year": parse_year(_first_of(raw, "year", "pub_year", "pubYear", "published_year", "publication_year", "issued", "published-print", "published-online", "firstPublicationDate", "PY")),
        "first_author_surname": first_author_surname(_first_of(raw, "authors", "author", "authorList", "authorString", "creator", "AU")),
        "venue": str(venue).strip(),
        "language": norm_language(_first_of(raw, "language", "lang", "LA")),
        "doc_type": str(_first_of(raw, "doc_type", "document_type", "publication_type", "pubType", "type") or "").strip().lower(),
        "references": refs if isinstance(refs, list) else [],
        "provenance": {"source_db": source_db, "round_id": round_id, "source_channel": channel, "locator": locator},
        "raw": raw,
    }
    rec["canonical_key"] = _build_canonical_key(rec)
    return rec


def match_candidates(a: dict[str, Any], b: dict[str, Any], thresh: float = 0.85) -> str:
    for tier, key in (("exact_doi", "doi"), ("exact_pmid", "pmid"), ("exact_pmcid", "pmcid"), ("exact_arxiv", "arxiv_id")):
        if a[key] and b[key] and a[key] == b[key]:
            return tier
    compat_author = surnames_compatible(a["first_author_surname"], b["first_author_surname"])
    same_year = bool(a["year"] and b["year"] and a["year"] == b["year"])
    if a["norm_title"] and b["norm_title"] and a["norm_title"] == b["norm_title"] and compat_author:
        return "exact_title_author"
    if a["norm_title_base"] and b["norm_title_base"] and (
        a["norm_title_base"] == b["norm_title_base"]
        or surname_translit_key(a["norm_title_base"]) == surname_translit_key(b["norm_title_base"])
    ) and (compat_author or same_year):
        return "edition_or_preprint_duplicate"
    if a["title"] and b["title"]:
        jacc = title_jaccard(a["title"], b["title"])
        if jacc >= thresh and a["first_author_surname"] and b["first_author_surname"] and compat_author:
            return "fuzzy_title_author"
        if jacc >= 0.90 and same_year:
            return "fuzzy_title_year"
    return ""


def _merge_cluster_payload(
    dst: dict[str, Any], src: dict[str, Any], match_tier: str,
    metadata_conflicts: list[dict[str, Any]], uncertainties: list[dict[str, Any]],
) -> None:
    src_provs = src["source_provenance"] if "source_provenance" in src else [src["provenance"]]
    src_tiers = src["match_tiers"] if "source_provenance" in src else [match_tier]
    dst["source_provenance"].extend(src_provs)
    dst["match_tiers"].extend([match_tier] if "source_provenance" not in src else [match_tier] + src_tiers[1:])
    for fill_k in ("abstract", "doi", "pmid", "pmcid", "arxiv_id", "venue", "language", "doc_type", "first_author_surname"):
        if not dst[fill_k] and src[fill_k]:
            dst[fill_k] = src[fill_k]
    if src.get("references"):
        dst["references"].extend(src["references"])
    dst["canonical_key"] = _build_canonical_key(dst)

    def add_conflict(field: str, val_a: Any, val_b: Any, desc: str) -> None:
        metadata_conflicts.append({
            "canonical_key": dst["canonical_key"], "field": field,
            "values": [{"source_db": dst["source_provenance"][0]["source_db"], "value": val_a}, {"source_db": src_provs[0]["source_db"], "value": val_b}],
        })
        uncertainties.append({"issue_type": "metadata_conflict", "description": desc, "manual_review_target": f"canonical:{dst['canonical_key']}"})

    if dst["year"] and src["year"] and dst["year"] != src["year"]:
        add_conflict("year", dst["year"], src["year"], f"Year mismatch ({dst['year']} vs {src['year']}) for {dst['canonical_key']}.")
    if dst["title"] and src["title"] and title_jaccard(dst["title"], src["title"]) < 0.75:
        add_conflict("title", dst["title"], src["title"], f"Divergent titles merged under {dst['canonical_key']}.")


def expand_term_variants(term: str, us_uk_pairs: list[tuple[str, str]]) -> list[str]:
    t = term.strip()
    if not t:
        return []
    out: list[str] = [t]
    m_acro = ACRONYM_PAREN_RE.match(t)
    if m_acro:
        out.extend([m_acro.group(1).strip(), m_acro.group(2).strip()])
    if "-" in t:
        out.append(t.replace("-", " "))
    elif " " in t and len(t.split()) == 2 and all(len(w) >= 3 for w in t.split()):
        out.append(t.replace(" ", "-"))
    low = t.lower()
    for uk, us in us_uk_pairs:
        if uk in low:
            out.append(re.sub(re.escape(uk), us, low, flags=re.I))
        elif us in low:
            out.append(re.sub(re.escape(us), uk, low, flags=re.I))
    if " " not in t and t.isascii() and len(t) >= 5:
        if low.endswith("s") and not low.endswith(("ss", "us", "is")):
            out.append(t[:-1])
        elif not low.endswith(("s", "x", "z")):
            out.append(t + "s")
    deduped, seen = [], set()
    for item in out:
        if item and item.lower() not in seen:
            seen.add(item.lower())
            deduped.append(item)
    return deduped


def _expand_seed_terms(seeds: list[str], us_uk_pairs: list[tuple[str, str]]) -> list[str]:
    expanded, seen = [], set()
    for st in seeds:
        for var in expand_term_variants(st, us_uk_pairs):
            if var.lower() not in seen:
                seen.add(var.lower())
                expanded.append(var)
    return expanded


def _load_expansion_rules() -> dict[str, Any]:
    rules_path = Path(__file__).resolve().parent.parent / "references" / "facet-expansion-rules.json"
    try:
        return json.loads(read_text_safe(rules_path)) if rules_path.exists() else {"us_uk_pairs": DEFAULT_US_UK_PAIRS}
    except json.JSONDecodeError:
        return {"us_uk_pairs": DEFAULT_US_UK_PAIRS}


def parse_facets(case_data: dict[str, Any], task_text: str = "") -> list[dict[str, Any]]:
    raw_pairs = _load_expansion_rules().get("us_uk_pairs") or DEFAULT_US_UK_PAIRS
    us_uk_pairs = [(str(p[0]).lower(), str(p[1]).lower()) for p in raw_pairs if isinstance(p, (list, tuple)) and len(p) >= 2]
    raw_facets = case_data.get("research_facets") or case_data.get("facets") or []
    facets: list[dict[str, Any]] = []

    if isinstance(raw_facets, list):
        for idx, f in enumerate(raw_facets):
            if isinstance(f, dict):
                fid = str(f.get("facet_id") or f.get("id") or f"F{idx+1}")
                base = _as_str_list(f.get("terms") or f.get("keywords"))
                extra = [x for ek in ("synonyms", "abbreviations", "aliases", "cross_lingual", "cross_lingual_terms", "expanded_terms") for x in _as_str_list(f.get(ek))]
                expanded = _expand_seed_terms(base + extra, us_uk_pairs)
                if expanded:
                    facets.append({"facet_id": fid, "label": str(f.get("label") or fid), "terms": base or expanded, "expanded_terms": expanded})
            elif isinstance(f, str) and f.strip():
                facets.append({"facet_id": f"F{idx+1}", "label": f.strip(), "terms": [f.strip()], "expanded_terms": expand_term_variants(f.strip(), us_uk_pairs)})
    elif isinstance(raw_facets, dict):
        for idx, (k, v) in enumerate(raw_facets.items()):
            base = _as_str_list(v)
            expanded = _expand_seed_terms(base, us_uk_pairs)
            if expanded:
                facets.append({"facet_id": f"F{idx+1}", "label": str(k), "terms": base, "expanded_terms": expanded})

    if not facets:
        q = str(case_data.get("research_question") or case_data.get("query") or case_data.get("topic") or task_text[:300] or "")
        stop = {"and", "the", "for", "with", "from", "into", "about", "that", "this", "search", "literature", "papers", "find", "task"}
        seen_tok = set()
        for tok in re.findall(r"[A-Za-z0-9\u4e00-\u9fff-]{3,}", q):
            if tok.lower() not in stop and tok.lower() not in seen_tok:
                seen_tok.add(tok.lower())
                facets.append({"facet_id": f"F{len(facets)+1}", "label": tok, "terms": [tok], "expanded_terms": expand_term_variants(tok, us_uk_pairs)})
                if len(facets) >= 4:
                    break
    return facets


def parse_constraints(case_data: dict[str, Any]) -> dict[str, Any]:
    raw_c = case_data.get("constraints") or case_data.get("inclusion_criteria") or {}
    if not isinstance(raw_c, dict):
        raw_c = {}
    y_min = raw_c.get("year_min") or raw_c.get("start_year") or case_data.get("year_min")
    y_max = raw_c.get("year_max") or raw_c.get("end_year") or case_data.get("year_max")
    dr = raw_c.get("date_range") or raw_c.get("year_range") or case_data.get("date_range")
    if isinstance(dr, str):
        yrs = re.findall(r"\b(19\d{2}|20\d{2})\b", dr)
        y_min, y_max = y_min or (int(yrs[0]) if yrs else None), y_max or (int(yrs[1]) if len(yrs) >= 2 else None)
    elif isinstance(dr, dict):
        y_min, y_max = y_min or dr.get("start") or dr.get("min"), y_max or dr.get("end") or dr.get("max")
    langs = _as_str_list(raw_c.get("allowed_languages") or raw_c.get("languages") or raw_c.get("language") or case_data.get("allowed_languages"))
    return {
        "year_min": int(y_min) if y_min is not None and str(y_min).isdigit() else None,
        "year_max": int(y_max) if y_max is not None and str(y_max).isdigit() else None,
        "allowed_languages": [norm_language(x) for x in langs if norm_language(x)],
        "allowed_doc_types": [x.lower() for x in _as_str_list(raw_c.get("allowed_doc_types") or raw_c.get("document_types") or raw_c.get("doc_types"))],
        "excluded_doc_types": [x.lower() for x in _as_str_list(raw_c.get("excluded_doc_types"))],
        "require_facet_match": bool(raw_c.get("require_facet_match", False)),
    }


def _evaluate_ie(cl: dict[str, Any], score: float, constraints: dict[str, Any]) -> tuple[str, str, str]:
    if not cl["title"].strip():
        return "excluded", "E_MISSING_CRITICAL_METADATA", "Record has empty title."
    yr = cl["year"]
    if yr is not None:
        if constraints["year_min"] is not None and yr < constraints["year_min"]:
            return "excluded", "E_OUTSIDE_TIME_WINDOW", f"Year {yr} < year_min {constraints['year_min']}."
        if constraints["year_max"] is not None and yr > constraints["year_max"]:
            return "excluded", "E_OUTSIDE_TIME_WINDOW", f"Year {yr} > year_max {constraints['year_max']}."
    if constraints["allowed_languages"] and cl["language"] and cl["language"] not in constraints["allowed_languages"]:
        return "excluded", "E_WRONG_LANGUAGE", f"Language {cl['language']!r} outside allowed {constraints['allowed_languages']}."
    dt = cl["doc_type"]
    if dt:
        if constraints["excluded_doc_types"] and any(ex in dt for ex in constraints["excluded_doc_types"]):
            return "excluded", "E_EXCLUDED_DOC_TYPE", f"Document type {dt!r} matches excluded list."
        if constraints["allowed_doc_types"] and not any(al in dt for al in constraints["allowed_doc_types"]):
            return "excluded", "E_EXCLUDED_DOC_TYPE", f"Document type {dt!r} outside allowed {constraints['allowed_doc_types']}."
    if constraints["require_facet_match"] and score == 0.0:
        return "excluded", "E_ZERO_FACET_MATCH", "Zero facet terms matched in title/abstract/keywords."
    return "included", "INCLUDED_MATCH", "Satisfies time/language/type constraints and search inclusion scope."


def _build_reference_graph(clusters: list[dict[str, Any]], case_data: dict[str, Any]) -> dict[str, Any]:
    doi_to_key = {cl["doi"]: cl["canonical_key"] for cl in clusters if cl["doi"]}
    title_to_key = {cl["norm_title_base"]: cl["canonical_key"] for cl in clusters if cl["norm_title_base"]}
    edges, in_degree, snowball, seen = [], {}, [], set()

    def register_ref(src_key: str, ref: Any) -> None:
        r_doi, r_title = "", ""
        if isinstance(ref, dict):
            r_doi, r_title = norm_doi(ref.get("doi") or ref.get("DOI")), str(ref.get("title") or ref.get("article-title") or "").strip()
        elif isinstance(ref, str):
            r_doi, r_title = (norm_doi(ref), "") if "/" in ref and ref.lower().startswith(("10.", "http")) else ("", ref.strip())
        tgt_key = doi_to_key.get(r_doi) or title_to_key.get(norm_title_base(r_title)) or ""
        if tgt_key and tgt_key != src_key:
            edges.append({"from": src_key, "to": tgt_key, "basis": "doi" if r_doi in doi_to_key else "title"})
            in_degree[tgt_key] = in_degree.get(tgt_key, 0) + 1
        elif (r_doi or r_title) and (sk := r_doi or norm_title_base(r_title)) not in seen:
            seen.add(sk)
            snowball.append({"doi": r_doi, "title": r_title, "cited_by": src_key, "retrieved": False})

    for cl in clusters:
        for ref in cl.get("references", []):
            register_ref(cl["canonical_key"], ref)
    for edge in (case_data.get("reference_graph") or case_data.get("citation_graph") or []):
        if isinstance(edge, dict):
            src_key = doi_to_key.get(norm_doi(edge.get("source_doi") or edge.get("from"))) or str(edge.get("from") or "UNKNOWN")
            register_ref(src_key, {"doi": edge.get("target_doi") or edge.get("to"), "title": edge.get("target_title", "")})
    return {"in_corpus_edges": edges, "in_degree_by_key": in_degree, "unretrieved_snowball_refs": snowball}


def _consolidate_clusters(clusters: list[dict[str, Any]], metadata_conflicts: list[dict[str, Any]], uncertainties: list[dict[str, Any]]) -> int:
    merged, changed = 0, True
    while changed:
        changed, i = False, 0
        while i < len(clusters):
            j = i + 1
            while j < len(clusters):
                if (tier := match_candidates(clusters[j], clusters[i])):
                    _merge_cluster_payload(clusters[i], clusters[j], tier, metadata_conflicts, uncertainties)
                    clusters.pop(j)
                    merged += 1
                    changed = True
                else:
                    j += 1
            i += 1
    for cl in clusters:
        cl["canonical_key"] = _build_canonical_key(cl)
    return merged


def analyze_directory(input_dir: Path) -> dict[str, Any]:
    case_path, task_path = input_dir / "case.json", input_dir / "task.md"
    task_text = read_text_safe(task_path) if task_path.exists() else ""
    uncertainties: list[dict[str, Any]] = []
    case_data: dict[str, Any] = {}
    has_case_json = case_path.exists()
    if has_case_json:
        try:
            loaded = json.loads(read_text_safe(case_path))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError as exc:
            uncertainties.append({"issue_type": "corrupt_case_json", "description": f"case.json invalid JSON: {exc}", "manual_review_target": "case.json"})
    else:
        uncertainties.append({"issue_type": "missing_case_json", "description": "case.json absent; operated via auto-discovery.", "manual_review_target": "input_dir"})

    case_id = str(case_data.get("case_id") or ("UNKNOWN_CASE" if not has_case_json else ""))
    facets, constraints = parse_facets(case_data, task_text=task_text), parse_constraints(case_data)
    raw_hits, query_gaps, executed_rounds, empty_or_error_rounds = [], [], [], []

    def add_hit(item: dict[str, Any], source_db: str, round_id: str, channel: str, locator: str) -> None:
        raw_hits.append(normalize_hit(item, len(raw_hits) + 1, source_db, round_id, channel, locator))

    def record_gap(rid: str, gtype: str, detail: str, itype: str, desc: str, target: str, err_sdb: str = "", err_reason: str = "") -> None:
        query_gaps.append({"round_id": rid, "gap_type": gtype, "detail": detail})
        if err_sdb:
            empty_or_error_rounds.append({"round_id": rid, "source_db": err_sdb, "reason": err_reason})
        uncertainties.append({"issue_type": itype, "description": desc, "manual_review_target": target})

    for r_idx, rnd in enumerate(case_data.get("search_rounds") or case_data.get("query_rounds") or []):
        if not isinstance(rnd, dict):
            continue
        rid, sdb = str(rnd.get("round_id") or f"R{r_idx+1}"), str(rnd.get("source_db") or "unknown_db")
        qstr, sfield, results = str(rnd.get("query_string") or ""), str(rnd.get("search_field") or "unspecified"), rnd.get("results") or []
        executed_rounds.append({"round_id": rid, "source_db": sdb, "search_field": sfield, "query_string": qstr, "hit_count": len(results)})
        if rnd.get("error") or rnd.get("status") == "error" or rnd.get("status_code") in (401, 403, 429, 500, 502, 503, 504):
            detail = str(rnd.get("error") or rnd.get("status_code"))
            record_gap(rid, "api_or_rate_limit_error", detail, "query_round_error", f"Round {rid} ({sdb}) reported error/rate limit ({detail}).", f"round:{rid}", sdb, detail)
        elif len(results) == 0:
            detail = f"Query '{qstr}' on {sdb} ({sfield}) returned 0 hits."
            record_gap(rid, "empty_result", detail, "empty_search_round", detail, f"round:{rid}", sdb, "empty_result")
        if sfield.lower() in ("title", "title_only", "author_only"):
            record_gap(rid, "narrow_field_restriction", f"Round {rid} restricted to '{sfield}'; recommend expanding to title_abstract_keywords.", "narrow_field_restriction", f"Round {rid} ({sdb}) used narrow field '{sfield}'.", f"round:{rid}")
        for h_idx, item in enumerate(results):
            if isinstance(item, dict):
                add_hit(item, sdb, rid, "query_round", f"search_rounds[{r_idx}].results[{h_idx}]")

    for i_idx, imp in enumerate(case_data.get("incremental_import_states", []) or []):
        if isinstance(imp, dict):
            imp_id, sdb = str(imp.get("state_id") or f"IMP{i_idx+1}"), str(imp.get("source_db") or "organizer_local_import")
            for h_idx, item in enumerate(imp.get("records", []) or []):
                if isinstance(item, dict):
                    add_hit(item, sdb, imp_id, "organizer_local_import", f"incremental_import_states[{i_idx}].records[{h_idx}]")

    for k in ("candidates", "records", "results"):
        if isinstance(val := case_data.get(k), list):
            for h_idx, item in enumerate(val):
                if isinstance(item, dict):
                    add_hit(item, str(item.get("source_db") or "case_json"), "CASE", "query_round", f"{k}[{h_idx}]")

    pdf_files: list[dict[str, Any]] = []
    structured_parsers = {".bib": (parse_bibtex_records, "entry"), ".ris": (parse_ris_records, "record"), ".xml": (parse_xml_records, "xml")}
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        rel, suf = p.relative_to(input_dir).as_posix(), p.suffix.lower()
        ch = "organizer_local_import" if "import" in rel.lower() else "query_round"
        if suf == ".json":
            try:
                recs, errs = extract_records_from_payload(json.loads(read_text_safe(p)))
                for h_idx, item in enumerate(recs):
                    add_hit(item, rel, p.stem, ch, f"{rel}[{h_idx}]")
                for e in errs:
                    record_gap(p.stem, "payload_error", str(e), "payload_error", f"{rel} reported API/payload error.", rel, rel, str(e))
            except (OSError, json.JSONDecodeError) as exc:
                uncertainties.append({"issue_type": "corrupt_json", "description": f"Failed to parse {rel}: {exc}", "manual_review_target": rel})
        elif suf == ".jsonl":
            for l_idx, line in enumerate(read_text_safe(p).splitlines(), start=1):
                if line.strip():
                    try:
                        if isinstance(item := json.loads(line), dict):
                            add_hit(item, rel, p.stem, ch, f"{rel}:line{l_idx}")
                    except json.JSONDecodeError as exc:
                        uncertainties.append({"issue_type": "corrupt_json", "description": f"Malformed JSONL {rel}:{l_idx}: {exc}", "manual_review_target": rel})
        elif suf in (".csv", ".tsv"):
            for h_idx, row in enumerate(csv.DictReader(read_text_safe(p).splitlines(), delimiter="\t" if suf == ".tsv" else ",")):
                add_hit(dict(row), rel, p.stem, ch, f"{rel}:row{h_idx+2}")
        elif suf in structured_parsers:
            parser_fn, tag = structured_parsers[suf]
            for h_idx, rec in enumerate(parser_fn(read_text_safe(p))):
                add_hit(rec, rel, p.stem, ch, f"{rel}:{tag}{h_idx+1}")
        elif suf == ".pdf":
            pdf_files.append(extract_pdf_snippet(p))

    clusters, metadata_conflicts, duplicates_merged = [], [], 0
    for hit in raw_hits:
        match = next(((cl, tier) for cl in clusters if (tier := match_candidates(hit, cl))), None)
        if match is None:
            cl = {k: hit[k] for k in (*CLUSTER_SHARED_FIELDS, "norm_title_base", "abstract", "keywords", "first_author_surname")}
            cl.update({"references": list(hit["references"]), "source_provenance": [hit["provenance"]], "match_tiers": ["primary"]})
            clusters.append(cl)
        else:
            duplicates_merged += 1
            _merge_cluster_payload(match[0], hit, match[1], metadata_conflicts, uncertainties)
    duplicates_merged += _consolidate_clusters(clusters, metadata_conflicts, uncertainties)

    ref_graph = _build_reference_graph(clusters, case_data)
    in_deg_map = ref_graph["in_degree_by_key"]
    ranked, ie_audit, reason_counts = [], [], {}
    for cl in clusters:
        haystack = f"{cl['title']} {cl['abstract']} {cl['keywords']}".lower()
        matched_f, missing_f, matched_terms = [], [], []
        for f in facets:
            if (hits_for_f := [t for t in (f.get("expanded_terms") or f["terms"]) if t.lower() in haystack]):
                matched_f.append(f["facet_id"])
                matched_terms.extend(hits_for_f[:3])
            else:
                missing_f.append(f["facet_id"])
        score = round(len(matched_f) / len(facets), 4) if facets else 0.0
        decision, rcode, rdetail = _evaluate_ie(cl, score, constraints)
        reason_counts[rcode] = reason_counts.get(rcode, 0) + 1
        ie_audit.append({"canonical_key": cl["canonical_key"], "screening_decision": decision, "reason_code": rcode, "reason_detail": rdetail})
        in_cit = in_deg_map.get(cl["canonical_key"], 0)
        basis = f"Matched facets {matched_f} ({matched_terms[:4]}) in title/abstract/keywords (score={score}); decision={decision} [{rcode}]; in_corpus_citations={in_cit}." if matched_f else f"Retrieved in local payload without direct facet match; decision={decision} [{rcode}]."
        entry = {k: cl[k] for k in CLUSTER_SHARED_FIELDS}
        entry.update({
            "facet_coverage_score": score, "matched_facets": matched_f, "missing_facets": missing_f,
            "matched_terms": matched_terms, "in_corpus_citation_count": in_cit,
            "identifier_completeness": sum(1 for x in (cl["doi"], cl["pmid"], cl["pmcid"], cl["arxiv_id"]) if x),
            "missing_fields": [fn for fn in ("doi", "year", "first_author_surname") if not cl[fn]],
            "screening_decision": decision, "reason_code": rcode, "relevance_basis": basis,
            "match_tiers": cl["match_tiers"], "source_provenance": cl["source_provenance"],
        })
        ranked.append(entry)

    ranked.sort(key=lambda x: (0 if x["screening_decision"] == "included" else 1, -x["facet_coverage_score"], -len(x["matched_terms"]), -x["in_corpus_citation_count"], -x["identifier_completeness"], -(x["year"] or 0), x["canonical_key"]))
    for idx, item in enumerate(ranked, 1):
        item["rank"] = idx

    recommended_bool = " AND ".join("(" + " OR ".join(f'"{t}"' for t in (f.get("expanded_terms") or f["terms"])) + ")" for f in facets)
    qr_hits = sum(1 for h in raw_hits if h["provenance"]["source_channel"] == "query_round")
    imp_hits = sum(1 for h in raw_hits if h["provenance"]["source_channel"] == "organizer_local_import")
    omission_risks = []
    if empty_or_error_rounds:
        omission_risks.append("One or more search rounds returned empty results or API/rate-limit errors.")
    if any(g.get("gap_type") == "narrow_field_restriction" for g in query_gaps):
        omission_risks.append("Title-only field restriction detected; abstracts/keywords not searched in that round.")
    if ref_graph["unretrieved_snowball_refs"]:
        omission_risks.append(f"{len(ref_graph['unretrieved_snowball_refs'])} backward-cited reference(s) in local graph were not retrieved.")

    status = "cannot_determine" if (not raw_hits and not pdf_files) else ("partial" if (metadata_conflicts or query_gaps or uncertainties) else "success")
    return {
        "case_id": case_id, "has_case_json": has_case_json, "status": status, "output_contract": case_data.get("output_contract", {}),
        "query_plan": {
            "research_facets": facets, "constraints": constraints, "executed_rounds": executed_rounds,
            "recommended_boolean_query": recommended_bool,
            "query_syntax_variants": {"boolean_standard": recommended_bool, "title_abs_key": f"TITLE-ABS-KEY({recommended_bool})" if recommended_bool else ""},
        },
        "dedup_summary": {"raw_hits_count": len(raw_hits), "unique_candidates_count": len(ranked), "duplicates_merged_count": duplicates_merged, "query_round_hits": qr_hits, "organizer_local_import_hits": imp_hits},
        "inclusion_exclusion_summary": {"total_unique": len(ie_audit), "included_count": sum(1 for x in ie_audit if x["screening_decision"] == "included"), "excluded_count": sum(1 for x in ie_audit if x["screening_decision"] == "excluded"), "by_reason_code": reason_counts},
        "inclusion_exclusion_audit": ie_audit, "ranked_candidates": ranked, "retained_reference_graph": ref_graph,
        "metadata_conflicts": metadata_conflicts, "query_gaps": query_gaps, "empty_or_error_rounds": empty_or_error_rounds,
        "coverage_risk_report": {"databases_queried": sorted({h["provenance"]["source_db"] for h in raw_hits}), "query_round_hits": qr_hits, "organizer_local_import_hits": imp_hits, "omission_risks": omission_risks, "live_remote_coverage": "not_checked_offline"},
        "uncertainties": uncertainties, "pdf_files": pdf_files,
        "boundary_disclosure": {"live_remote_coverage": "not_checked_offline", "incremental_import_separated": True},
    }


def render_markdown(data: dict[str, Any]) -> str:
    ds, ie = data["dedup_summary"], data["inclusion_exclusion_summary"]
    lines = [
        f"# Academic Literature Search Report (`{data['case_id']}`)", "", f"- **Status**: `{data['status']}`",
        f"- **Recommended Boolean Query**: `{data['query_plan']['recommended_boolean_query']}`",
        f"- **Hits**: raw={ds['raw_hits_count']}, unique={ds['unique_candidates_count']}, duplicates_merged={ds['duplicates_merged_count']} (query_round={ds['query_round_hits']}, import={ds['organizer_local_import_hits']})",
        f"- **Screening**: included={ie['included_count']}, excluded={ie['excluded_count']}",
        f"- **Conflicts**: {len(data['metadata_conflicts'])} | **Query Gaps**: {len(data['query_gaps'])}", "", "## Top Ranked Candidates",
    ]
    lines.extend(f"{c['rank']}. `{c['canonical_key']}` [{c['screening_decision']}:{c['reason_code']}] (score={c['facet_coverage_score']}) — {c['title']}" for c in data["ranked_candidates"][:20])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Plan queries, deduplicate, screen, and rank academic literature.")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()
    res = analyze_directory(resolve_input_dir(args.input_dir or None))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(f"Wrote search analysis to {out_p} (status={res['status']}, unique={res['dedup_summary']['unique_candidates_count']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
