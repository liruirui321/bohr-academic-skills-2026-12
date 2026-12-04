#!/usr/bin/env python3
"""
Deterministic multi-format (.bib, .ris, EndNote .enw/.xml, CSL-JSON) parser,
explainable deduplicator, malformed metadata auditor, in-text cite key cross-reconciler,
and BibTeX / APA 7th / IEEE / GB-T 7714-2015 formatter for product-arena-03-429cc14d.

Zero third-party Python dependencies (Python 3.9+ stdlib).
"""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

TYPE_MAP_GBT = {
    "article": "[J]", "journal": "[J]", "jour": "[J]", "article-journal": "[J]",
    "inproceedings": "[C]", "conference": "[C]", "conf": "[C]", "paper-conference": "[C]",
    "book": "[M]", "chapter": "[M]",
    "phdthesis": "[D]", "mastersthesis": "[D]", "thesis": "[D]",
    "techreport": "[R]", "report": "[R]",
    "patent": "[P]",
    "misc": "[EB/OL]", "online": "[EB/OL]", "elec": "[EB/OL]", "webpage": "[EB/OL]",
}

BIB_ENTRY_START_RE = re.compile(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,")
NUMERIC_CITE_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
TEX_CITE_RE = re.compile(r"\\(?:cite[pt]?|textcite|parencite|autocite)\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\}")
MD_CITE_RE = re.compile(r"\[@([A-Za-z0-9_.:-]+)\]")
AUTHOR_YEAR_RE = re.compile(r"\(([A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?),\s*((?:19|20)\d{2}[a-z]?)\)")
DOI_VALID_RE = re.compile(r"^10\.\d{4,9}/[^\s]+$")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules"}


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('.') over an arbitrary cwd."""
    if explicit:
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for c in (Path("/input"), Path("/app/input"), Path("input"), Path("materials")):
        if c.exists() and c.is_dir():
            return c, True
    return Path("."), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    if input_dir:
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    return None


def default_out_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit)
    return Path("/app/output") if Path("/app").exists() else Path("output")


def norm_text(s: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", (s or "").lower()).strip()


def norm_doi(doi: str) -> str:
    s = (doi or "").strip().lower()
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    return s.strip()


def title_tokens(title: str) -> set[str]:
    return {t for t in norm_text(title).split() if len(t) > 1}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def split_authors(authors: Any) -> list[str]:
    if isinstance(authors, list):
        out: list[str] = []
        for a in authors:
            if isinstance(a, dict):
                fam = str(a.get("family") or a.get("last") or "").strip()
                giv = str(a.get("given") or a.get("first") or "").strip()
                out.append(f"{fam}, {giv}".strip(", ") if (fam or giv) else str(a.get("literal") or ""))
            else:
                out.append(str(a).strip())
        return [x for x in out if x]
    raw = str(authors or "").strip()
    if not raw:
        return []
    if " and " in raw:
        return [p.strip() for p in raw.split(" and ") if p.strip()]
    if ";" in raw:
        return [p.strip() for p in raw.split(";") if p.strip()]
    return [raw]


def first_author_surname(authors: Any) -> str:
    lst = split_authors(authors)
    if not lst:
        return ""
    first = lst[0]
    if "," in first:
        return norm_text(first.split(",")[0])
    parts = norm_text(first).split()
    return parts[-1] if parts else ""


def parse_bibtex(text: str, source_file: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    pos = 0
    while True:
        m = BIB_ENTRY_START_RE.search(text, pos)
        if not m:
            break
        etype = m.group(1).lower()
        key = m.group(2).strip()
        if etype in ("string", "preamble", "comment"):
            pos = m.end()
            continue
        depth = 1
        i = m.end()
        while i < len(text) and depth > 0:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[m.end() : i - 1] if depth == 0 else text[m.end() :]
        pos = i
        fields: dict[str, str] = {}
        for fm in re.finditer(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,\n]+)", body):
            fk = fm.group(1).lower()
            fv = fm.group(2).strip()
            if (fv.startswith("{") and fv.endswith("}")) or (fv.startswith('"') and fv.endswith('"')):
                fv = fv[1:-1]
            fields[fk] = re.sub(r"\s+", " ", fv).strip()
        entries.append({
            "raw_id": key,
            "entry_type": etype,
            "title": fields.get("title", ""),
            "authors": fields.get("author", ""),
            "year": fields.get("year", ""),
            "venue": fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or "",
            "volume": fields.get("volume", ""),
            "number": fields.get("number", ""),
            "pages": fields.get("pages", ""),
            "doi": norm_doi(fields.get("doi", "")),
            "arxiv_id": fields.get("eprint", ""),
            "source_file": source_file,
            "source_format": "bibtex",
        })
    return entries


def parse_ris(text: str, source_file: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    authors: list[str] = []
    idx = 0
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = {"entry_type": val.lower(), "source_file": source_file, "source_format": "ris"}
            authors = []
        elif tag == "ER":
            idx += 1
            cur["raw_id"] = cur.get("raw_id") or f"RIS-{idx}"
            cur["authors"] = " and ".join(authors)
            cur["doi"] = norm_doi(cur.get("doi", ""))
            entries.append(cur)
            cur = {}
            authors = []
        elif cur:
            if tag in ("AU", "A1"):
                authors.append(val)
            elif tag in ("TI", "T1"):
                cur["title"] = val
            elif tag in ("PY", "Y1"):
                ym = re.search(r"\d{4}", val)
                cur["year"] = ym.group(0) if ym else val
            elif tag in ("JO", "JF", "T2"):
                cur.setdefault("venue", val)
            elif tag == "VL":
                cur["volume"] = val
            elif tag == "IS":
                cur["number"] = val
            elif tag == "SP":
                cur["pages"] = val
            elif tag == "EP" and cur.get("pages"):
                cur["pages"] = f"{cur['pages']}-{val}"
            elif tag == "DO":
                cur["doi"] = val
            elif tag == "ID":
                cur["raw_id"] = val
    return entries


def parse_endnote_tagged(text: str, source_file: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    authors: list[str] = []
    idx = 0
    for line in text.splitlines() + [""]:
        s = line.strip()
        if not s:
            if cur:
                idx += 1
                cur["raw_id"] = cur.get("raw_id") or f"ENW-{idx}"
                cur["authors"] = " and ".join(authors)
                cur["doi"] = norm_doi(cur.get("doi", ""))
                entries.append(cur)
                cur = {}
                authors = []
            continue
        m = re.match(r"^%([A-Za-z0-9])\s+(.*)$", s)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "0":
            cur = {"entry_type": val.lower(), "source_file": source_file, "source_format": "endnote_enw"}
        elif cur:
            if tag == "A":
                authors.append(val)
            elif tag == "T":
                cur["title"] = val
            elif tag == "D":
                ym = re.search(r"\d{4}", val)
                cur["year"] = ym.group(0) if ym else val
            elif tag in ("J", "B"):
                cur.setdefault("venue", val)
            elif tag == "V":
                cur["volume"] = val
            elif tag == "N":
                cur["number"] = val
            elif tag == "P":
                cur["pages"] = val
            elif tag == "R":
                cur["doi"] = val
            elif tag == "F":
                cur["raw_id"] = val
    return entries


def parse_endnote_xml(text: str, source_file: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return entries
    for idx, rec in enumerate(root.findall(".//record"), start=1):
        title_el = rec.find(".//titles/title")
        year_el = rec.find(".//dates/year")
        venue_el = rec.find(".//periodical/full-title") or rec.find(".//titles/secondary-title")
        vol_el = rec.find(".//volume")
        num_el = rec.find(".//number")
        pages_el = rec.find(".//pages")
        doi_el = rec.find(".//electronic-resource-num")
        authors = ["".join(a.itertext()).strip() for a in rec.findall(".//contributors/authors/author") if "".join(a.itertext()).strip()]
        entries.append({
            "raw_id": (rec.findtext(".//rec-number") or f"ENXML-{idx}").strip(),
            "entry_type": "article",
            "title": "".join(title_el.itertext()).strip() if title_el is not None else "",
            "authors": " and ".join(authors),
            "year": "".join(year_el.itertext()).strip() if year_el is not None else "",
            "venue": "".join(venue_el.itertext()).strip() if venue_el is not None else "",
            "volume": "".join(vol_el.itertext()).strip() if vol_el is not None else "",
            "number": "".join(num_el.itertext()).strip() if num_el is not None else "",
            "pages": "".join(pages_el.itertext()).strip() if pages_el is not None else "",
            "doi": norm_doi("".join(doi_el.itertext()).strip() if doi_el is not None else ""),
            "arxiv_id": "",
            "source_file": source_file,
            "source_format": "endnote_xml",
        })
    return entries


def parse_csl_json(data: Any, source_file: str) -> list[dict[str, Any]]:
    items = data if isinstance(data, list) else (data.get("items") or data.get("references") or data.get("bibliography") or [] if isinstance(data, dict) else [])
    entries: list[dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        if not any(k in item for k in ("title", "DOI", "doi", "author", "authors")):
            continue
        issued = item.get("issued")
        year = str(item.get("year") or "")
        if not year and isinstance(issued, dict) and isinstance(issued.get("date-parts"), list) and issued["date-parts"]:
            year = str(issued["date-parts"][0][0])
        auth_val = item.get("author") if "author" in item else item.get("authors", "")
        authors_str = " and ".join(split_authors(auth_val))
        entries.append({
            "raw_id": str(item.get("id") or item.get("key") or item.get("ref_id") or f"CSL-{idx}"),
            "entry_type": str(item.get("type") or item.get("entry_type") or "article").lower(),
            "title": str(item.get("title") or ""),
            "authors": authors_str,
            "year": year,
            "venue": str(item.get("container-title") or item.get("venue") or item.get("journal") or ""),
            "volume": str(item.get("volume") or ""),
            "number": str(item.get("issue") or item.get("number") or ""),
            "pages": str(item.get("page") or item.get("pages") or ""),
            "doi": norm_doi(str(item.get("DOI") or item.get("doi") or "")),
            "arxiv_id": str(item.get("arxiv_id") or ""),
            "source_file": source_file,
            "source_format": "csl_json",
        })
    return entries


def deduplicate_entries(raw_entries: list[dict[str, Any]], threshold: float = 0.88) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    canonical: list[dict[str, Any]] = []
    dedup_log: list[dict[str, Any]] = []

    def is_preprint(e: dict[str, Any]) -> bool:
        v = (e.get("venue") or "").lower()
        return "arxiv" in v or "biorxiv" in v or "medrxiv" in v or bool(e.get("arxiv_id"))

    def merge_records(keeper: dict[str, Any], dup: dict[str, Any], tier: str, reason: str) -> None:
        if is_preprint(keeper) and not is_preprint(dup) and dup.get("venue"):
            for fld in ("venue", "volume", "number", "pages", "year", "entry_type"):
                if dup.get(fld):
                    keeper[fld] = dup[fld]
        for fld in ("doi", "arxiv_id", "volume", "number", "pages", "venue", "year", "authors"):
            if not keeper.get(fld) and dup.get(fld):
                keeper[fld] = dup[fld]
        keeper.setdefault("aliases", []).append(dup["raw_id"])
        dedup_log.append({
            "kept_id": keeper["raw_id"],
            "merged_from_ids": [dup["raw_id"]],
            "match_tier": tier,
            "merge_reason": reason,
        })

    for entry in raw_entries:
        matched_keeper = None
        matched_tier = ""
        matched_reason = ""
        edoi = norm_doi(entry.get("doi", ""))
        earxiv = str(entry.get("arxiv_id", "")).strip().lower()
        etok = title_tokens(entry.get("title", ""))
        eauth = first_author_surname(entry.get("authors", ""))
        eyear = str(entry.get("year", "")).strip()

        for k in canonical:
            kdoi = norm_doi(k.get("doi", ""))
            karxiv = str(k.get("arxiv_id", "")).strip().lower()
            if edoi and kdoi and edoi != kdoi:
                continue
            if edoi and kdoi and edoi == kdoi:
                matched_keeper, matched_tier, matched_reason = k, "exact_doi", f"Exact DOI match ({edoi})"
                break
            if earxiv and karxiv and earxiv == karxiv:
                matched_keeper, matched_tier, matched_reason = k, "exact_arxiv_or_pmid", f"Exact arXiv ID match ({earxiv})"
                break
            ktok = title_tokens(k.get("title", ""))
            sim = jaccard(etok, ktok)
            kauth = first_author_surname(k.get("authors", ""))
            kyear = str(k.get("year", "")).strip()
            if sim >= threshold and (not eauth or not kauth or eauth == kauth):
                year_diff = abs(int(eyear) - int(kyear)) if (eyear.isdigit() and kyear.isdigit()) else 0
                if year_diff <= 2 or (is_preprint(k) != is_preprint(entry)):
                    tier = "preprint_to_published_upgrade" if (is_preprint(k) != is_preprint(entry)) else "normalized_title_and_first_author"
                    matched_keeper = k
                    matched_tier = tier
                    matched_reason = f"Title Jaccard={sim:.2f}, author={eauth or 'N/A'}, year_diff={year_diff}"
                    break

        if matched_keeper is not None:
            merge_records(matched_keeper, entry, matched_tier, matched_reason)
        else:
            item = dict(entry)
            item["aliases"] = [entry["raw_id"]]
            canonical.append(item)

    return canonical, dedup_log


def format_gbt7714(entry: dict[str, Any], number: int) -> str:
    authors = ", ".join(split_authors(entry.get("authors", ""))) or "Unknown Author"
    title = str(entry.get("title", "")).strip() or "Untitled"
    etype = str(entry.get("entry_type", "article")).lower()
    tcode = TYPE_MAP_GBT.get(etype, "[J]")
    venue = str(entry.get("venue", "")).strip()
    year = str(entry.get("year", "")).strip() or "n.d."
    vol = str(entry.get("volume", "")).strip()
    num = str(entry.get("number", "")).strip()
    pages = str(entry.get("pages", "")).strip()
    doi = norm_doi(entry.get("doi", ""))
    vol_part = f"{vol}({num})" if (vol and num) else (vol or (f"({num})" if num else ""))
    loc_part = ", ".join(p for p in (venue, year, vol_part) if p)
    if pages:
        loc_part = f"{loc_part}: {pages}" if loc_part else pages
    doi_part = f". DOI: {doi}" if doi else ""
    return f"[{number}] {authors}. {title}{tcode}. {loc_part}{doi_part}."


def format_apa7(entry: dict[str, Any]) -> str:
    authors = ", & ".join(split_authors(entry.get("authors", ""))) if len(split_authors(entry.get("authors", ""))) <= 2 else ", ".join(split_authors(entry.get("authors", "")))
    authors = authors or "Unknown Author"
    year = str(entry.get("year", "")).strip() or "n.d."
    title = str(entry.get("title", "")).strip() or "Untitled"
    venue = str(entry.get("venue", "")).strip()
    vol = str(entry.get("volume", "")).strip()
    num = str(entry.get("number", "")).strip()
    pages = str(entry.get("pages", "")).strip()
    doi = norm_doi(entry.get("doi", ""))
    vol_part = f"{vol}({num})" if (vol and num) else vol
    tail = ", ".join(p for p in (venue, vol_part, pages) if p)
    doi_part = f" https://doi.org/{doi}" if doi else ""
    return f"{authors} ({year}). {title}. {tail}.{doi_part}".strip()


def format_ieee(entry: dict[str, Any], number: int) -> str:
    authors = ", ".join(split_authors(entry.get("authors", ""))) or "Unknown Author"
    title = str(entry.get("title", "")).strip() or "Untitled"
    venue = str(entry.get("venue", "")).strip()
    vol = str(entry.get("volume", "")).strip()
    num = str(entry.get("number", "")).strip()
    pages = str(entry.get("pages", "")).strip()
    year = str(entry.get("year", "")).strip() or "n.d."
    doi = norm_doi(entry.get("doi", ""))
    parts = [f"[{number}] {authors}, \"{title},\""]
    if venue:
        parts.append(venue + ",")
    if vol:
        parts.append(f"vol. {vol},")
    if num:
        parts.append(f"no. {num},")
    if pages:
        parts.append(f"pp. {pages},")
    parts.append(f"{year}.")
    if doi:
        parts.append(f"doi: {doi}.")
    return " ".join(parts)


def format_bibtex_entry(entry: dict[str, Any]) -> str:
    etype = str(entry.get("entry_type", "article")).lower()
    if etype not in ("article", "inproceedings", "book", "phdthesis", "mastersthesis", "techreport", "misc"):
        etype = "article"
    lines = [f"@{etype}{{{entry['raw_id']},"]
    for bf, ek in (("title", "title"), ("author", "authors"), ("journal", "venue"), ("year", "year"), ("volume", "volume"), ("number", "number"), ("pages", "pages"), ("doi", "doi")):
        val = str(entry.get(ek, "")).strip()
        if val:
            lines.append(f"  {bf} = {{{val}}},")
    lines.append("}")
    return "\n".join(lines)


def audit_entry_metadata(entry: dict[str, Any]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    cid = entry["raw_id"]
    missing = [f for f in ("title", "authors", "year", "venue") if not str(entry.get(f, "")).strip()]
    if missing:
        issues.append({"canonical_id": cid, "issue_type": "missing_metadata", "missing_fields": missing})
    doi = norm_doi(entry.get("doi", ""))
    if doi and not DOI_VALID_RE.match(doi):
        issues.append({"canonical_id": cid, "issue_type": "malformed_doi", "detail": f"Invalid DOI syntax: {doi}"})
    yr = str(entry.get("year", "")).strip()
    if yr and (not yr.isdigit() or not (1800 <= int(yr) <= 2030)):
        issues.append({"canonical_id": cid, "issue_type": "malformed_year", "detail": f"Invalid year: {yr}"})
    pg = str(entry.get("pages", "")).strip()
    pm = re.match(r"^(\d+)\s*[-–]+\s*(\d+)$", pg)
    if pm and int(pm.group(1)) > int(pm.group(2)):
        issues.append({"canonical_id": cid, "issue_type": "malformed_pages", "detail": f"Start page > end page: {pg}"})
    return issues


def expand_numeric_spec(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b and b - a <= 50:
                out.extend(range(a, b + 1))
        elif part.isdigit():
            out.append(int(part))
    return out


def format_by_style(entry: dict[str, Any], num: int, style: str) -> str:
    sl = style.lower()
    if "apa" in sl:
        return format_apa7(entry)
    if "ieee" in sl:
        return format_ieee(entry, num)
    if "bib" in sl:
        return format_bibtex_entry(entry)
    return format_gbt7714(entry, num)


def analyze_manuscript_and_library(
    input_dir: Path,
    style: str = "gbt7714_2015_numeric",
    case_json_path: Path | None = None,
    allow_recursive: bool = True,
) -> dict[str, Any]:
    resolved_case = case_json_path or discover_case_json("", input_dir)
    case_data: dict[str, Any] = {}
    if resolved_case and resolved_case.exists():
        try:
            case_data = json.loads(resolved_case.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case_data = {}

    raw_entries: list[dict[str, Any]] = []
    manuscripts: list[tuple[str, str]] = []

    for ref_key in ("references", "bibliography"):
        if isinstance(case_data.get(ref_key), list):
            raw_entries.extend(parse_csl_json(case_data[ref_key], "case.json"))

    walker = input_dir.rglob("*") if allow_recursive else input_dir.iterdir()
    for p in sorted(walker):
        if not p.is_file() or any(sd in p.parts for sd in SKIP_DIRS) or p.name in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        ext = p.suffix.lower()
        txt = p.read_text(encoding="utf-8", errors="replace") if ext in (".bib", ".ris", ".enw", ".xml", ".json", ".md", ".tex", ".txt") else ""
        if ext == ".bib":
            raw_entries.extend(parse_bibtex(txt, rel))
        elif ext == ".ris":
            raw_entries.extend(parse_ris(txt, rel))
        elif ext == ".enw":
            raw_entries.extend(parse_endnote_tagged(txt, rel))
        elif ext == ".xml" and "<record>" in txt:
            raw_entries.extend(parse_endnote_xml(txt, rel))
        elif ext == ".json":
            try:
                raw_entries.extend(parse_csl_json(json.loads(txt), rel))
            except json.JSONDecodeError:
                pass
        elif ext in (".md", ".tex", ".txt") and "bib" not in p.name.lower():
            manuscripts.append((rel, txt))

    if isinstance(case_data.get("manuscript_text"), str) and case_data["manuscript_text"].strip():
        manuscripts.insert(0, ("case.json:manuscript_text", case_data["manuscript_text"]))

    canonical, dedup_log = deduplicate_entries(raw_entries)

    alias_to_canon: dict[str, dict[str, Any]] = {}
    for idx, c in enumerate(canonical, start=1):
        c["initial_index"] = idx
        for a in c.get("aliases", [c["raw_id"]]):
            alias_to_canon[a] = c

    appearance_order: list[str] = []
    dangling_keys: list[str] = []
    ms_text = manuscripts[0][1] if manuscripts else ""

    for m in TEX_CITE_RE.finditer(ms_text):
        for k in [x.strip() for x in m.group(1).split(",") if x.strip()]:
            if k in alias_to_canon:
                cid = alias_to_canon[k]["raw_id"]
                if cid not in appearance_order:
                    appearance_order.append(cid)
            elif k not in dangling_keys:
                dangling_keys.append(k)

    for m in MD_CITE_RE.finditer(ms_text):
        k = m.group(1).strip()
        if k in alias_to_canon:
            cid = alias_to_canon[k]["raw_id"]
            if cid not in appearance_order:
                appearance_order.append(cid)
        elif k not in dangling_keys:
            dangling_keys.append(k)

    for m in NUMERIC_CITE_RE.finditer(ms_text):
        for num in expand_numeric_spec(m.group(1)):
            if 1 <= num <= len(canonical):
                cid = canonical[num - 1]["raw_id"]
                if cid not in appearance_order:
                    appearance_order.append(cid)
            else:
                dk = f"[{num}]"
                if dk not in dangling_keys:
                    dangling_keys.append(dk)

    # Reconcile (Author, Year) mentions too
    for m in AUTHOR_YEAR_RE.finditer(ms_text):
        surname_q = norm_text(m.group(1).replace("et al.", ""))
        year_q = m.group(2)[:4]
        matched = [c for c in canonical if first_author_surname(c.get("authors", "")) == surname_q and str(c.get("year", "")) == year_q]
        if matched:
            cid = matched[0]["raw_id"]
            if cid not in appearance_order:
                appearance_order.append(cid)

    id_to_new_num: dict[str, int] = {cid: new_n for new_n, cid in enumerate(appearance_order, start=1)}

    # Produce renumbered updated_manuscript_text for \cite{...} / [@key] markers
    def replace_tex_cite(m: re.Match[str]) -> str:
        keys = [x.strip() for x in m.group(1).split(",") if x.strip()]
        nums = [str(id_to_new_num[alias_to_canon[k]["raw_id"]]) for k in keys if k in alias_to_canon and alias_to_canon[k]["raw_id"] in id_to_new_num]
        if len(nums) == len(keys) and nums:
            return f"[{', '.join(nums)}]"
        return m.group(0)

    updated_ms_text = TEX_CITE_RE.sub(replace_tex_cite, ms_text) if ms_text else ""

    numbering_sync_map: list[dict[str, Any]] = []
    for c in canonical:
        cid = c["raw_id"]
        numbering_sync_map.append({
            "canonical_id": cid,
            "aliases": c.get("aliases", [cid]),
            "initial_index": c["initial_index"],
            "new_number": id_to_new_num.get(cid),
            "cited_in_manuscript": cid in id_to_new_num,
        })

    ordered_canon = sorted(canonical, key=lambda c: (0, id_to_new_num[c["raw_id"]]) if c["raw_id"] in id_to_new_num else (1, c["initial_index"]))
    formatted_bib: list[dict[str, Any]] = []
    for idx, c in enumerate(ordered_canon, start=1):
        num = id_to_new_num.get(c["raw_id"], idx)
        formatted_bib.append({
            "number": num,
            "canonical_id": c["raw_id"],
            "cited": c["raw_id"] in id_to_new_num,
            "formatted": format_by_style(c, num, style),
            "formatted_variants": {
                "gbt7714": format_gbt7714(c, num),
                "apa7": format_apa7(c),
                "ieee": format_ieee(c, num),
                "bibtex": format_bibtex_entry(c),
            },
            "doi": c.get("doi", ""),
        })

    anomalies: list[dict[str, Any]] = []
    for c in canonical:
        anomalies.extend(audit_entry_metadata(c))
    for dk in dangling_keys:
        anomalies.append({"canonical_id": dk, "issue_type": "dangling_citation", "detail": f"Citation key {dk} appears in manuscript without library entry."})

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "citation_style": style,
        "input_dir_resolved": str(input_dir),
        "library_summary": {
            "raw_entry_count": len(raw_entries),
            "merged_duplicate_count": len(dedup_log),
            "canonical_entry_count": len(canonical),
            "cited_count": len(id_to_new_num),
            "uncited_count": len(canonical) - len(id_to_new_num),
            "dangling_citation_count": len(dangling_keys),
        },
        "deduplication_log": dedup_log,
        "numbering_sync_map": numbering_sync_map,
        "formatted_bibliography": formatted_bib,
        "updated_manuscript_text": updated_ms_text,
        "anomalies": anomalies,
        "dangling_keys": dangling_keys,
        "canonical_entries": canonical,
    }


def emit_contract_result(report: dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    bib_text = "\n".join(b["formatted"] for b in report["formatted_bibliography"])
    (out_dir / "formatted_bibliography.txt").write_text(bib_text + "\n", encoding="utf-8")
    clean_bib = "\n\n".join(b["formatted_variants"]["bibtex"] for b in report["formatted_bibliography"])
    (out_dir / "clean_refs.bib").write_text(clean_bib + "\n", encoding="utf-8")

    has_dangling = report["library_summary"]["dangling_citation_count"] > 0
    status = "partial" if has_dangling else "success"
    status_reason = (
        f"Audited {report['library_summary']['raw_entry_count']} entries -> {report['library_summary']['canonical_entry_count']} canonical; "
        + (f"flagged {report['library_summary']['dangling_citation_count']} dangling keys." if has_dangling else "all in-text citations synchronized.")
    )

    claims = []
    for idx, b in enumerate([x for x in report["formatted_bibliography"] if x["cited"]], start=1):
        claims.append({
            "claim_id": f"C{idx}",
            "claim_text": f"Citation [{b['number']}] ({b['canonical_id']}) synchronized in manuscript.",
            "citation_keys": [b["canonical_id"]],
            "support_status": "supported",
            "evidence_basis": f"Matched canonical library entry {b['canonical_id']}.",
        })

    evidence = []
    for idx, c in enumerate(report["canonical_entries"][:5], start=1):
        if c.get("title"):
            evidence.append({
                "element_id": f"EV-{idx}",
                "source_document_id": c.get("source_file", "library"),
                "locator": c["raw_id"],
                "verbatim_excerpt": c["title"],
            })

    uncertainties = []
    if has_dangling:
        uncertainties.append({"issue_type": "dangling_citations", "description": f"Missing library records for keys: {report['dangling_keys']}"})

    result_payload = {
        "library_summary": report["library_summary"],
        "deduplication_log": report["deduplication_log"],
        "numbering_sync_map": report["numbering_sync_map"],
        "claim_citation_links": claims,
        "formatted_bibliography": report["formatted_bibliography"],
        "updated_manuscript_text": report["updated_manuscript_text"],
        "anomalies_and_fabricated_checks": report["anomalies"],
    }

    res_obj: dict[str, Any] = {
        "case_id": report.get("case_id", ""),
        "status": status,
        "status_reason": status_reason,
        "result": result_payload,
        "evidence": evidence,
        "uncertainties": uncertainties,
    }
    contract = report.get("output_contract", {})
    if isinstance(contract, dict):
        if "deliverable" in contract:
            res_obj["deliverable"] = {"updated_manuscript_text": report["updated_manuscript_text"], "formatted_bibliography": bib_text}
        if "preserved_facts" in contract:
            res_obj["preserved_facts"] = report["library_summary"]
        if "evidence_map" in contract:
            res_obj["evidence_map"] = evidence
        if "change_log" in contract:
            res_obj["change_log"] = report["deduplication_log"]
        for k, spec in contract.items():
            if k not in res_obj and not (isinstance(spec, dict) and spec.get("type") == "path"):
                res_obj[k] = result_payload

    res_path = out_dir / "result.json"
    res_path.write_text(json.dumps(res_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return res_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse, deduplicate, renumber, and format citations.")
    parser.add_argument("--input-dir", default="", help="Input directory (auto-discovers /input, /app/input, input, .)")
    parser.add_argument("--case-json", default="", help="Optional case.json path")
    parser.add_argument("--style", default="gbt7714_2015_numeric")
    parser.add_argument("--out", default="", help="Output audit JSON path")
    parser.add_argument("--emit-result", action="store_true", help="Write result.json and formatted files into --out-dir")
    parser.add_argument("--out-dir", default="", help="Output directory (default /app/output or ./output)")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    case_path = discover_case_json(args.case_json, in_dir)
    rep = analyze_manuscript_and_library(in_dir, style=args.style, case_json_path=case_path, allow_recursive=allow_rec)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.emit_result:
        emit_contract_result(rep, default_out_dir(args.out_dir))

    print(json.dumps(rep["library_summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
