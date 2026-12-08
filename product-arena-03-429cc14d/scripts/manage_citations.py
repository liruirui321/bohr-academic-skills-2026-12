#!/usr/bin/env python3
"""
Deterministic multi-format bibliography parser (BibTeX with nested braces/@string/
@preamble/@comment, RIS, CSL-JSON, EndNote .enw, plain reference lists), explainable
deduplicator with field-completeness merge, cross-reference reconciler, sequential 1..N
renumberer, and GB/T 7714-2015 / APA 7th / IEEE / Vancouver / BibTeX formatter.

Zero third-party Python dependencies (Python 3.9+ stdlib).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

TYPE_MAP_GBT = {
    "article": "[J]", "journal": "[J]", "jour": "[J]", "article-journal": "[J]",
    "inproceedings": "[C]", "conference": "[C]", "conf": "[C]", "paper-conference": "[C]",
    "book": "[M]", "chapter": "[M]", "incollection": "[M]",
    "phdthesis": "[D]", "mastersthesis": "[D]", "thesis": "[D]",
    "techreport": "[R]", "report": "[R]", "patent": "[P]",
    "misc": "[EB/OL]", "online": "[EB/OL]", "elec": "[EB/OL]", "webpage": "[EB/OL]",
}
NUMERIC_CITE_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
TEX_CITE_RE = re.compile(r"\\(?:cite[pt]?|textcite|parencite|autocite|footcite|fullcite)\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\}")
MD_CITE_RE = re.compile(r"\[@([^\]]+)\]")
AUTHOR_YEAR_GROUP_RE = re.compile(r"\(([^()]*?(?:19|20)\d{2}[a-z]?[^()]*)\)")
AUTHOR_YEAR_ITEM_RE = re.compile(
    r"^\s*([A-Z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff\-'.]+(?:\s+(?:et\s+al\.|and\s+[A-Z][A-Za-z\-'.]+|&\s+[A-Z][A-Za-z\-'.]+)|\s*等)?)\s*[,，]\s*((?:19|20)\d{2})([a-z]?)\s*$"
)
DOI_VALID_RE = re.compile(r"^10\.\d{4,9}/[^\s]+$")
NON_AUTHOR_PREFIXES = {"e.g", "i.e", "see", "cf", "fig", "table", "section", "eq", "approx", "ca", "vol", "no", "pp"}
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules"}
RIS_SIMPLE = {"TI": "title", "T1": "title", "CT": "title", "VL": "volume", "IS": "number", "DO": "doi", "DI": "doi", "ID": "raw_id"}
ENW_SIMPLE = {"T": "title", "V": "volume", "N": "number", "P": "pages", "R": "doi", "F": "raw_id"}


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    if explicit: return Path(explicit), True
    if case_json and Path(case_json).exists(): return Path(case_json).resolve().parent, True
    for cand in (Path("/input"), Path("/app/input"), Path("input"), Path("materials")):
        if cand.exists() and cand.is_dir(): return cand, True
    return Path("."), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands = ([Path(explicit)] if explicit else []) + ([input_dir / "case.json"] if input_dir else []) + [Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")]
    return next((c for c in cands if c.exists() and c.is_file()), None)


def norm_text(s: str) -> str: return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", (s or "").lower()).strip()
def norm_doi(doi: str) -> str: return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", (doi or "").strip(), flags=re.I).rstrip(".,; ").lower()
def title_tokens(title: str) -> set[str]: return {t for t in norm_text(title).split() if len(t) > 1}
def jaccard(a: set[str], b: set[str]) -> float: return (len(a & b) / len(a | b)) if (a and b) else 0.0


def split_authors(authors: Any) -> list[str]:
    if isinstance(authors, list):
        out = [
            f"{str(a.get('family') or a.get('last') or '').strip()}, {str(a.get('given') or a.get('first') or '').strip()}".strip(", ") or str(a.get("literal") or "").strip()
            if isinstance(a, dict) else str(a).strip()
            for a in authors
        ]
        return [x for x in out if x]
    raw = str(authors or "").strip()
    if not raw: return []
    if " and " in raw: return [p.strip() for p in re.split(r"\s+and\s+", raw) if p.strip()]
    return [p.strip() for p in raw.split(";") if p.strip()] if ";" in raw else [raw]


def first_author_surname(authors: Any) -> str:
    lst = split_authors(authors)
    if not lst: return ""
    first = lst[0].strip()
    if "," in first: return norm_text(first.split(",")[0])
    if re.search(r"[\u4e00-\u9fff]", first): return norm_text(first)
    parts = norm_text(first).split()
    return parts[-1] if parts else ""


def _make_entry(raw_id: str, entry_type: str, source_file: str, source_format: str, **fields: Any) -> dict[str, Any]:
    return {
        "raw_id": str(raw_id or ""), "entry_type": str(entry_type or "article").lower(),
        "title": str(fields.get("title") or ""), "authors": str(fields.get("authors") or ""),
        "year": str(fields.get("year") or ""), "venue": str(fields.get("venue") or ""),
        "volume": str(fields.get("volume") or ""), "number": str(fields.get("number") or ""),
        "pages": str(fields.get("pages") or ""), "doi": norm_doi(str(fields.get("doi") or "")),
        "arxiv_id": str(fields.get("arxiv_id") or ""), "pmid": str(fields.get("pmid") or ""),
        "source_file": source_file, "source_format": source_format,
    }


def _unwrap_protection_braces(s: str) -> str:
    """Remove BibTeX case-protection braces while keeping _{...}, ^{...}, and \\cmd{...}."""
    stack: list[tuple[int, bool]] = []
    remove: set[int] = set()
    for i, ch in enumerate(s):
        if (ch == "\\" and i + 1 < len(s)) or (i > 0 and s[i - 1] == "\\"):
            continue
        if ch == "{":
            prev = s[:i].rstrip()
            keep = (i > 0 and s[i - 1] in ("_", "^")) or bool(re.search(r"\\[A-Za-z]+(?:\[[^\]]*\])?$", prev)) or (prev.endswith("}") and bool(re.search(r"\\[A-Za-z]+(?:\{[^}]*\})+\s*$", prev)))
            stack.append((i, keep))
        elif ch == "}" and stack:
            oi, keep = stack.pop()
            if not keep:
                remove.update((oi, i))
    return s if not remove else "".join(ch for idx, ch in enumerate(s) if idx not in remove)


def _strip_bib_braces(val: str) -> str:
    s = val.strip()
    while (s.startswith("{") and s.endswith("}")) or (s.startswith('"') and s.endswith('"')):
        if s.startswith("{"):
            depth, spanned = 0, True
            for idx, ch in enumerate(s):
                depth += 1 if ch == "{" else (-1 if ch == "}" else 0)
                if depth == 0 and idx < len(s) - 1:
                    spanned = False
                    break
            if spanned and depth == 0:
                s = s[1:-1].strip()
                continue
        elif s.startswith('"'):
            s = s[1:-1].strip()
            continue
        break
    return re.sub(r"\s+", " ", _unwrap_protection_braces(s)).strip()


def _scan_balanced_block(text: str, open_idx: int) -> tuple[str, int]:
    """Return (inner_body, index_after_closing) for '{...}' or '(...)'."""
    open_ch, close_ch = text[open_idx], ("}" if text[open_idx] == "{" else ")")
    depth, i, in_quotes = 1, open_idx + 1, False
    while i < len(text) and depth > 0:
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            i += 2
            continue
        if ch == '"' and depth == 1 and open_ch == "{":
            in_quotes = not in_quotes
        elif not in_quotes:
            depth += 1 if ch == open_ch else (-1 if ch == close_ch else 0)
        i += 1
    return (text[open_idx + 1 : i - 1] if depth == 0 else text[open_idx + 1 :]), i


def _parse_bib_fields(body: str, strings: dict[str, str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    i, n = 0, len(body)
    while i < n:
        while i < n and body[i] in " \t\r\n,":
            i += 1
        km = re.match(r"([A-Za-z_][A-Za-z0-9_:-]*)\s*=", body[i:])
        if not km:
            nxt = body.find(",", i)
            if nxt == -1:
                break
            i = nxt + 1
            continue
        fk, i, parts = km.group(1).lower(), i + km.end(), []
        while i < n:
            while i < n and body[i] in " \t\r\n":
                i += 1
            if i >= n:
                break
            if body[i] == "{":
                val, i = _scan_balanced_block(body, i)
                parts.append(val)
            elif body[i] == '"':
                j, buf, bd = i + 1, [], 0
                while j < n:
                    if body[j] == "\\" and j + 1 < n:
                        buf.append(body[j : j + 2]); j += 2; continue
                    if body[j] == "{": bd += 1
                    elif body[j] == "}" and bd > 0: bd -= 1
                    elif body[j] == '"' and bd == 0: j += 1; break
                    buf.append(body[j]); j += 1
                i = j
                parts.append("".join(buf))
            else:
                tm = re.match(r"([A-Za-z0-9_.:/-]+)", body[i:])
                if not tm:
                    break
                i += tm.end()
                parts.append(strings.get(tm.group(1).lower(), tm.group(1)))
            while i < n and body[i] in " \t\r\n":
                i += 1
            if i < n and body[i] == "#":
                i += 1
                continue
            break
        fields[fk] = _strip_bib_braces("".join(parts))
    return fields


def parse_bibtex(text: str, source_file: str) -> list[dict[str, Any]]:
    entries, strings, pos, n = [], {}, 0, len(text)
    while pos < n:
        at_idx = text.find("@", pos)
        if at_idx == -1:
            break
        hm = re.match(r"@([A-Za-z]+)\s*([{(])", text[at_idx:])
        if not hm:
            pos = at_idx + 1
            continue
        etype = hm.group(1).lower()
        body, pos = _scan_balanced_block(text, at_idx + hm.start(2))
        if etype in ("preamble", "comment"):
            continue
        if etype == "string":
            strings.update({sk.lower(): sv for sk, sv in _parse_bib_fields(body, strings).items()})
            continue
        comma_idx = body.find(",")
        if comma_idx == -1 or not body[:comma_idx].strip():
            continue
        f = _parse_bib_fields(body[comma_idx + 1 :], strings)
        entries.append(_make_entry(
            body[:comma_idx].strip(), etype, source_file, "bibtex",
            title=f.get("title", ""), authors=f.get("author", ""), year=f.get("year", ""),
            venue=f.get("journal") or f.get("booktitle") or f.get("publisher") or "",
            volume=f.get("volume", ""), number=f.get("number", ""), pages=f.get("pages", ""),
            doi=f.get("doi", ""), arxiv_id=f.get("eprint", ""), pmid=f.get("pmid", ""),
        ))
    return entries


def _flush_tagged(cur: dict[str, Any], authors: list[str], idx: int, prefix: str, source_file: str, fmt: str) -> dict[str, Any]:
    rec = dict(cur)
    rid, etype = rec.pop("raw_id", "") or f"{prefix}-{idx}", rec.pop("entry_type", "article")
    return _make_entry(rid, etype, source_file, fmt, **rec, authors=" and ".join(authors))


def parse_ris(text: str, source_file: str) -> list[dict[str, Any]]:
    entries, cur, authors, idx, last_tag = [], {}, [], 0, ""

    def flush() -> None:
        nonlocal idx, cur, authors, last_tag
        if cur:
            idx += 1
            entries.append(_flush_tagged(cur, authors, idx, "RIS", source_file, "ris"))
            cur, authors, last_tag = {}, [], ""

    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line)
        if not m:
            if cur and line.strip() and last_tag in ("TI", "T1", "CT", "JO", "JF", "T2", "JA", "BT"):
                fld = "title" if last_tag in ("TI", "T1", "CT") else "venue"
                cur[fld] = f"{cur.get(fld, '')} {line.strip()}".strip()
            continue
        tag, val = m.group(1), m.group(2).strip()
        last_tag = tag
        if tag == "TY": flush(); cur = {"entry_type": val.lower()}
        elif tag == "ER": flush()
        elif cur:
            if tag in ("AU", "A1"): authors.append(val)
            elif tag in RIS_SIMPLE: cur[RIS_SIMPLE[tag]] = val
            elif tag in ("PY", "Y1", "DA"): cur["year"] = (re.search(r"\d{4}", val) or [val])[0] if re.search(r"\d{4}", val) else val
            elif tag in ("JO", "JF", "T2", "JA", "BT"): cur.setdefault("venue", val)
            elif tag == "SP": cur["pages"] = val
            elif tag == "EP": cur["pages"] = f"{cur['pages']}-{val}" if (cur.get("pages") and "-" not in cur["pages"]) else (cur.get("pages") or val)
    flush()
    return entries


def parse_endnote_tagged(text: str, source_file: str) -> list[dict[str, Any]]:
    entries, cur, authors, idx = [], {}, [], 0
    for line in text.splitlines() + [""]:
        s = line.strip()
        if not s:
            if cur:
                idx += 1
                entries.append(_flush_tagged(cur, authors, idx, "ENW", source_file, "endnote_enw"))
                cur, authors = {}, []
            continue
        m = re.match(r"^%([A-Za-z0-9])\s+(.*)$", s)
        if not m: continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "0": cur = {"entry_type": val.lower()}
        elif cur:
            if tag == "A": authors.append(val)
            elif tag in ENW_SIMPLE: cur[ENW_SIMPLE[tag]] = val
            elif tag == "D": cur["year"] = re.search(r"\d{4}", val).group(0) if re.search(r"\d{4}", val) else val
            elif tag in ("J", "B"): cur.setdefault("venue", val)
    return entries


def parse_csl_json(data: Any, source_file: str) -> list[dict[str, Any]]:
    items = data if isinstance(data, list) else (data.get("items") or data.get("references") or data.get("bibliography") or [] if isinstance(data, dict) else [])
    entries: list[dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict) or not any(k in item for k in ("title", "DOI", "doi", "author", "authors", "id", "key", "ref_id")):
            continue
        issued, year = item.get("issued"), str(item.get("year") or "")
        if not year and isinstance(issued, dict) and isinstance(issued.get("date-parts"), list) and issued["date-parts"]:
            dp = issued["date-parts"][0]
            if isinstance(dp, list) and dp:
                year = str(dp[0])
        auth_val = item.get("author") if "author" in item else item.get("authors", "")
        entries.append(_make_entry(
            str(item.get("id") or item.get("key") or item.get("ref_id") or f"CSL-{idx}"),
            str(item.get("type") or item.get("entry_type") or "article"),
            source_file, "csl_json",
            title=item.get("title", ""), authors=" and ".join(split_authors(auth_val)), year=year,
            venue=item.get("container-title") or item.get("venue") or item.get("journal") or item.get("publisher") or "",
            volume=item.get("volume", ""), number=item.get("issue") or item.get("number") or "",
            pages=item.get("page") or item.get("pages") or "",
            doi=str(item.get("DOI") or item.get("doi") or ""),
            arxiv_id=item.get("arxiv_id") or item.get("eprint") or "", pmid=item.get("PMID") or item.get("pmid") or "",
        ))
    return entries


def parse_plain_references(text: str, source_file: str) -> list[dict[str, Any]]:
    """Parse numbered or author-year plain reference lines cleanly without inventing fields."""
    entries: list[dict[str, Any]] = []
    for idx, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        num_m = re.match(r"^(?:\[(\d+)\]|(\d+)\.)\s+(.+)$", line)
        raw_id = f"PLAIN-{num_m.group(1) or num_m.group(2)}" if num_m else f"PLAIN-{idx}"
        body = num_m.group(3).strip() if num_m else line
        doi_m = re.search(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)(10\.\d{4,9}/[^\s,;]+)", body, re.I)
        doi = norm_doi(doi_m.group(1)) if doi_m else ""
        body_clean = (body[: doi_m.start()] + " " + body[doi_m.end() :]).strip() if doi_m else body
        ym = re.search(r"\b((?:19|20)\d{2})\b", body_clean)
        year = ym.group(1) if ym else ""
        ay_m = re.match(r"^(.+?)\s*\(((?:19|20)\d{2})\)\.\s*([^.]+)\.\s*(.*)$", body_clean)
        if ay_m:
            authors, year, title, rest = ay_m.group(1).strip(), ay_m.group(2).strip(), ay_m.group(3).strip(), ay_m.group(4).strip().rstrip(".")
        else:
            segs = [s.strip() for s in re.split(r"\.\s+", body_clean) if s.strip()]
            authors = segs[0] if segs else ""
            title = re.sub(r"\[(?:J|C|M|D|R|P|EB/OL)\]$", "", segs[1] if len(segs) >= 2 else "").strip()
            rest = segs[2] if len(segs) >= 3 else ""
        if not title and not doi:
            continue
        pg_m = re.search(r"(?:pp\.?\s*|:\s*)(\d+\s*[-–]\s*\d+)", body_clean)
        entries.append(_make_entry(
            raw_id, "article", source_file, "plain_text",
            title=title, authors=authors, year=year,
            venue=rest.split(",")[0].strip() if rest else "",
            pages=re.sub(r"\s+", "", pg_m.group(1)) if pg_m else "", doi=doi,
        ))
    return entries


def deduplicate_entries(raw_entries: list[dict[str, Any]], threshold: float = 0.85) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    canonical, dedup_log = [], []

    def is_preprint(e: dict[str, Any]) -> bool:
        v = (e.get("venue") or "").lower()
        return any(tok in v for tok in ("arxiv", "biorxiv", "medrxiv")) or bool(e.get("arxiv_id"))

    def merge_records(keeper: dict[str, Any], dup: dict[str, Any], tier: str, reason: str) -> None:
        if is_preprint(keeper) and not is_preprint(dup) and dup.get("venue"):
            for fld in ("venue", "volume", "number", "pages", "year", "entry_type"):
                if dup.get(fld):
                    keeper[fld] = dup[fld]
        for fld in ("title", "doi", "arxiv_id", "pmid", "volume", "number", "pages", "venue", "year", "authors"):
            if not keeper.get(fld) and dup.get(fld):
                keeper[fld] = dup[fld]
            elif fld == "authors" and len(str(dup.get(fld, ""))) > len(str(keeper.get(fld, ""))) and first_author_surname(dup.get(fld)) == first_author_surname(keeper.get(fld)):
                keeper[fld] = dup[fld]
        keeper.setdefault("aliases", []).append(dup["raw_id"])
        dedup_log.append({"kept_id": keeper["raw_id"], "merged_from_ids": [dup["raw_id"]], "match_tier": tier, "merge_reason": reason})

    for entry in raw_entries:
        matched: tuple[dict[str, Any], str, str] | None = None
        edoi, earxiv, epmid = norm_doi(entry.get("doi", "")), str(entry.get("arxiv_id", "")).strip().lower(), str(entry.get("pmid", "")).strip()
        etok, eauth, eyear = title_tokens(entry.get("title", "")), first_author_surname(entry.get("authors", "")), str(entry.get("year", "")).strip()
        for k in canonical:
            kdoi, karxiv, kpmid = norm_doi(k.get("doi", "")), str(k.get("arxiv_id", "")).strip().lower(), str(k.get("pmid", "")).strip()
            if edoi and kdoi and edoi != kdoi:
                continue  # Anti-false-merge: conflicting DOIs never merge
            if edoi and kdoi and edoi == kdoi:
                matched = (k, "preprint_to_published_upgrade" if (is_preprint(k) != is_preprint(entry)) else "exact_doi", f"Exact DOI match ({edoi})")
                break
            if earxiv and karxiv and earxiv == karxiv:
                matched = (k, "exact_arxiv_or_pmid", f"Exact arXiv ID match ({earxiv})"); break
            if epmid and kpmid and epmid == kpmid:
                matched = (k, "exact_arxiv_or_pmid", f"Exact PMID match ({epmid})"); break
            sim = jaccard(etok, title_tokens(k.get("title", "")))
            kauth, kyear = first_author_surname(k.get("authors", "")), str(k.get("year", "")).strip()
            if sim >= threshold and (not eauth or not kauth or eauth == kauth):
                ydiff = abs(int(eyear) - int(kyear)) if (eyear.isdigit() and kyear.isdigit()) else 0
                if ydiff <= 2 or (is_preprint(k) != is_preprint(entry)):
                    tier = "preprint_to_published_upgrade" if (is_preprint(k) != is_preprint(entry)) else "normalized_title_and_first_author"
                    matched = (k, tier, f"Title Jaccard={sim:.2f}, author={eauth or 'N/A'}, year_diff={ydiff}"); break
        if matched:
            merge_records(matched[0], entry, matched[1], matched[2])
        else:
            canonical.append({**entry, "aliases": [entry["raw_id"]]})
    return canonical, dedup_log


def _end_dot(s: str) -> str:
    s = s.strip()
    return "" if not s else (s if s.endswith(".") else f"{s}.")


def _fmt_parts(entry: dict[str, Any]) -> tuple[list[str], str, str, str, str, str, str, str, str]:
    auths = split_authors(entry.get("authors", ""))
    title = str(entry.get("title", "")).strip().rstrip(".") or "Untitled"
    venue = str(entry.get("venue", "")).strip().rstrip(".")
    year = str(entry.get("year", "")).strip() or "n.d."
    vol, num, pages = str(entry.get("volume", "")).strip(), str(entry.get("number", "")).strip(), str(entry.get("pages", "")).strip()
    return auths, title, venue, year, vol, num, pages, norm_doi(entry.get("doi", "")), (f"{vol}({num})" if (vol and num) else vol)


def format_gbt7714(entry: dict[str, Any], number: int) -> str:
    auths, title, venue, year, _, num, pages, doi, vol_num = _fmt_parts(entry)
    tcode = TYPE_MAP_GBT.get(str(entry.get("entry_type", "article")).lower(), "[J]")
    loc = ", ".join(p for p in (venue, year, vol_num or (f"({num})" if num else "")) if p)
    if pages:
        loc = f"{loc}: {pages}" if loc else pages
    return f"[{number}] {_end_dot(', '.join(auths) or 'Unknown Author')} {title}{tcode}. {_end_dot(loc)}{f' DOI: {doi}.' if doi else ''}".strip()


def format_apa7(entry: dict[str, Any]) -> str:
    auths, title, venue, year, _, _, pages, doi, vol_num = _fmt_parts(entry)
    authors = f"{auths[0]}, & {auths[1]}" if len(auths) == 2 else (", ".join(auths[:-1]) + f", & {auths[-1]}" if len(auths) > 2 else (auths[0] if auths else "Unknown Author"))
    tail = ", ".join(p for p in (venue, vol_num, pages) if p)
    return f"{authors} ({year}). {title}.{(' ' + _end_dot(tail)) if tail else ''}{f' https://doi.org/{doi}' if doi else ''}".strip()


def format_ieee(entry: dict[str, Any], number: int) -> str:
    auths, title, venue, year, vol, num, pages, doi, _ = _fmt_parts(entry)
    parts = [f'[{number}] {", ".join(auths) or "Unknown Author"}, "{title},"']
    parts.extend(f"{pre}{val}," for val, pre in ((venue, ""), (vol, "vol. "), (num, "no. "), (pages, "pp. ")) if val)
    parts.append(f"{year}.")
    if doi:
        parts.append(f"doi: {doi}.")
    return " ".join(parts)


def format_vancouver(entry: dict[str, Any], number: int) -> str:
    auths, title, venue, year, _, _, pages, doi, vol_num = _fmt_parts(entry)
    pub = f"{year};{vol_num}" if vol_num else year
    if pages:
        pub = f"{pub}:{pages}"
    tail = f"{_end_dot(venue)} {_end_dot(pub)}" if venue else _end_dot(pub)
    return f"[{number}] {_end_dot(', '.join(auths) or 'Unknown Author')} {title}. {tail}{f' doi:{doi}' if doi else ''}".strip()


def format_bibtex_entry(entry: dict[str, Any]) -> str:
    etype = str(entry.get("entry_type", "article")).lower()
    if etype not in ("article", "inproceedings", "book", "phdthesis", "mastersthesis", "techreport", "incollection", "misc"):
        etype = "article"
    lines = [f"@{etype}{{{entry['raw_id']},"]
    for bf, ek in (("title", "title"), ("author", "authors"), ("journal", "venue"), ("year", "year"), ("volume", "volume"), ("number", "number"), ("pages", "pages"), ("doi", "doi")):
        if str(entry.get(ek, "")).strip():
            lines.append(f"  {bf} = {{{str(entry[ek]).strip()}}},")
    lines.append("}")
    return "\n".join(lines)


def format_by_style(entry: dict[str, Any], num: int, style: str) -> str:
    sl = style.lower()
    if "apa" in sl: return format_apa7(entry)
    if "ieee" in sl: return format_ieee(entry, num)
    if "vancouver" in sl: return format_vancouver(entry, num)
    if "bib" in sl: return format_bibtex_entry(entry)
    return format_gbt7714(entry, num)


def audit_entry_metadata(entry: dict[str, Any]) -> list[dict[str, Any]]:
    issues, cid = [], entry["raw_id"]
    missing = [f for f in ("title", "authors", "year", "venue") if not str(entry.get(f, "")).strip()]
    if missing:
        issues.append({"canonical_id": cid, "issue_type": "missing_metadata", "missing_fields": missing})
    doi, etype = norm_doi(entry.get("doi", "")), str(entry.get("entry_type", "article")).lower()
    if doi and not DOI_VALID_RE.match(doi):
        issues.append({"canonical_id": cid, "issue_type": "malformed_doi", "detail": f"Invalid DOI syntax: {doi}"})
    elif not doi and not entry.get("arxiv_id") and etype in ("article", "journal", "jour", "article-journal", "inproceedings", "conference", "conf", "paper-conference"):
        issues.append({"canonical_id": cid, "issue_type": "missing_doi", "detail": f"Journal/conference entry {cid} lacks DOI or arXiv identifier."})
    yr = str(entry.get("year", "")).strip()
    if yr and (not yr.isdigit() or not (1800 <= int(yr) <= 2030)):
        issues.append({"canonical_id": cid, "issue_type": "malformed_year", "detail": f"Invalid year: {yr}"})
    pm = re.match(r"^(\d+)\s*[-–]+\s*(\d+)$", str(entry.get("pages", "")).strip())
    if pm and int(pm.group(1)) > int(pm.group(2)):
        issues.append({"canonical_id": cid, "issue_type": "malformed_pages", "detail": f"Start page > end page: {entry.get('pages')}"})
    return issues


def _resolve_author_year_item(seg: str, canonical: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    """Match an Author-Year citation item with co-author & et al. disambiguation."""
    im = AUTHOR_YEAR_ITEM_RE.match(seg.strip())
    if not im or im.group(1).strip().lower().rstrip(".") in NON_AUTHOR_PREFIXES:
        return None, None
    raw_auth, year_q = im.group(1).strip(), im.group(2)
    co_m = re.search(r"\s+(?:and|&)\s+([A-Z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff\-'.]+)\s*$", raw_auth, re.I)
    coauthor_q = norm_text(co_m.group(1)) if co_m else ""
    has_etal = bool(re.search(r"(?:\bet\s+al\.|\s*等)\s*$", raw_auth, re.I))
    surname_q = norm_text(re.sub(r"(?:\s+et\s+al\.|\s*等|\s+(?:and|&)\s+.+)$", "", raw_auth, flags=re.I).strip())

    candidates = [c for c in canonical if str(c.get("year", "")).strip() == year_q and first_author_surname(c.get("authors", "")) == surname_q]
    if not candidates:
        return None, f"{raw_auth}, {year_q}{im.group(3)}"

    scored: list[tuple[int, int, dict[str, Any]]] = []
    for idx, c in enumerate(candidates):
        surnames = [first_author_surname(a) for a in split_authors(c.get("authors", ""))]
        score = (100 if coauthor_q in surnames[1:] else (-100 if len(surnames) == 1 else -20)) if coauthor_q else (
            (30 if len(surnames) >= 3 else (15 if len(surnames) >= 2 else 0)) if has_etal else (10 if len(surnames) == 1 else 0)
        )
        scored.append((score, -idx, c))
    scored.sort(reverse=True)
    if coauthor_q and scored[0][0] < 0:
        return None, f"{raw_auth}, {year_q}{im.group(3)}"
    return scored[0][2]["raw_id"], None


def expand_numeric_spec(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part)
        if m and int(m.group(1)) <= int(m.group(2)) and int(m.group(2)) - int(m.group(1)) <= 50:
            out.extend(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.isdigit():
            out.append(int(part))
    return out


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

    raw_entries, manuscripts, plain_refs = [], [], []
    for rk in ("references", "bibliography"):
        if isinstance(case_data.get(rk), list):
            raw_entries.extend(parse_csl_json(case_data[rk], "case.json"))
    if isinstance(case_data.get("plain_references"), str) and case_data["plain_references"].strip():
        raw_entries.extend(parse_plain_references(case_data["plain_references"], "case.json:plain_references"))

    for p in sorted(input_dir.rglob("*") if allow_recursive else input_dir.iterdir()):
        if not p.is_file() or any(sd in p.parts for sd in SKIP_DIRS) or p.name in ("case.json", "task.md"): continue
        rel, ext = p.relative_to(input_dir).as_posix(), p.suffix.lower()
        if ext not in (".bib", ".ris", ".enw", ".json", ".md", ".tex", ".txt"): continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        if ext == ".bib": raw_entries.extend(parse_bibtex(txt, rel))
        elif ext == ".ris": raw_entries.extend(parse_ris(txt, rel))
        elif ext == ".enw": raw_entries.extend(parse_endnote_tagged(txt, rel))
        elif ext == ".json":
            try: raw_entries.extend(parse_csl_json(json.loads(txt), rel))
            except json.JSONDecodeError: pass
        elif any(tok in p.name.lower() for tok in ("ref", "bib", "citation", "literature")): plain_refs.append((rel, txt))
        else: manuscripts.append((rel, txt))

    for rel, txt in plain_refs:
        raw_entries.extend(parse_plain_references(txt, rel))
    if isinstance(case_data.get("manuscript_text"), str) and case_data["manuscript_text"].strip():
        manuscripts.insert(0, ("case.json:manuscript_text", case_data["manuscript_text"]))

    canonical, dedup_log = deduplicate_entries(raw_entries)
    alias_to_canon: dict[str, dict[str, Any]] = {}
    for idx, c in enumerate(canonical, start=1):
        c["initial_index"] = idx
        for a in c.get("aliases", [c["raw_id"]]):
            alias_to_canon[a] = c

    ms_text = "\n\n".join(txt for _, txt in manuscripts) if manuscripts else ""
    events: list[tuple[int, str, Any]] = []
    events.extend((m.start(), "keys", [x.strip() for x in m.group(1).split(",") if x.strip()]) for m in TEX_CITE_RE.finditer(ms_text))
    events.extend((m.start(), "keys", [x.strip().lstrip("@") for x in re.split(r"[;,]", m.group(1)) if x.strip()]) for m in MD_CITE_RE.finditer(ms_text))
    events.extend((m.start(), "nums", expand_numeric_spec(m.group(1))) for m in NUMERIC_CITE_RE.finditer(ms_text))
    events.extend((m.start(), "ay", m.group(1)) for m in AUTHOR_YEAR_GROUP_RE.finditer(ms_text))
    events.sort(key=lambda x: x[0])

    appearance_order, dangling_keys = [], []

    def mark_cited(cid: str) -> None:
        if cid and cid not in appearance_order: appearance_order.append(cid)

    def mark_dangling(dk: str) -> None:
        if dk and dk not in dangling_keys: dangling_keys.append(dk)

    for _, kind, payload in events:
        if kind == "keys":
            for k in payload:
                mark_cited(alias_to_canon[k]["raw_id"]) if k in alias_to_canon else mark_dangling(k)
        elif kind == "nums":
            for num in payload:
                mark_cited(canonical[num - 1]["raw_id"]) if 1 <= num <= len(canonical) else mark_dangling(f"[{num}]")
        elif kind == "ay":
            for seg in payload.split(";"):
                cid, dk = _resolve_author_year_item(seg, canonical)
                mark_cited(cid) if cid else mark_dangling(dk or "")

    id_to_new_num = {cid: n for n, cid in enumerate(appearance_order, start=1)}
    is_numeric_style = not ("apa" in style.lower() or "bib" in style.lower())

    def _replace_keys(raw_keys: list[str], fallback: str) -> str:
        nums = [id_to_new_num[alias_to_canon[k]["raw_id"]] for k in raw_keys if k in alias_to_canon and alias_to_canon[k]["raw_id"] in id_to_new_num]
        return f"[{', '.join(str(x) for x in sorted(nums))}]" if (nums and len(nums) == len(raw_keys)) else fallback

    def _replace_ay(m: re.Match[str]) -> str:
        segs = [s.strip() for s in m.group(1).split(";") if s.strip()]
        nums = []
        for seg in segs:
            cid, _ = _resolve_author_year_item(seg, canonical)
            if not cid or cid not in id_to_new_num:
                return m.group(0)
            nums.append(id_to_new_num[cid])
        return f"[{', '.join(str(x) for x in sorted(nums))}]" if nums else m.group(0)

    updated_ms_text = ms_text
    if ms_text and is_numeric_style:
        updated_ms_text = TEX_CITE_RE.sub(lambda m: _replace_keys([x.strip() for x in m.group(1).split(",") if x.strip()], m.group(0)), updated_ms_text)
        updated_ms_text = MD_CITE_RE.sub(lambda m: _replace_keys([x.strip().lstrip("@") for x in re.split(r"[;,]", m.group(1)) if x.strip()], m.group(0)), updated_ms_text)
        updated_ms_text = AUTHOR_YEAR_GROUP_RE.sub(_replace_ay, updated_ms_text)

    uncited_entries = [c["raw_id"] for c in canonical if c["raw_id"] not in id_to_new_num]
    numbering_sync_map = [
        {"canonical_id": c["raw_id"], "aliases": c.get("aliases", [c["raw_id"]]), "initial_index": c["initial_index"], "new_number": id_to_new_num.get(c["raw_id"]), "cited_in_manuscript": c["raw_id"] in id_to_new_num}
        for c in canonical
    ]
    ordered_canon = sorted(canonical, key=lambda c: (0, id_to_new_num[c["raw_id"]]) if c["raw_id"] in id_to_new_num else (1, c["initial_index"]))
    formatted_bib = []
    for idx, c in enumerate(ordered_canon, start=1):
        num = id_to_new_num.get(c["raw_id"], idx)
        formatted_bib.append({
            "number": num, "canonical_id": c["raw_id"], "cited": c["raw_id"] in id_to_new_num,
            "formatted": format_by_style(c, num, style),
            "formatted_variants": {"gbt7714": format_gbt7714(c, num), "apa7": format_apa7(c), "ieee": format_ieee(c, num), "vancouver": format_vancouver(c, num), "bibtex": format_bibtex_entry(c)},
            "doi": c.get("doi", ""),
        })

    anomalies = [iss for c in canonical for iss in audit_entry_metadata(c)]
    anomalies.extend({"canonical_id": dk, "issue_type": "dangling_citation", "detail": f"Citation {dk} appears in manuscript without matching library entry."} for dk in dangling_keys)
    blocking = [a for a in anomalies if a["issue_type"] in ("dangling_citation", "malformed_doi", "malformed_year", "malformed_pages", "missing_metadata", "missing_doi")]
    status = "partial" if (dangling_keys or blocking) else "success"
    status_reason = f"Reconciled {len(raw_entries)} raw entries into {len(canonical)} canonical records ({len(id_to_new_num)} cited); " + (f"flagged {len(blocking)} issue(s) requiring attention." if blocking else "all citations and metadata verified cleanly.")

    return {
        "case_id": case_data.get("case_id", ""), "citation_style": style, "status": status, "status_reason": status_reason,
        "library_summary": {"raw_entry_count": len(raw_entries), "merged_duplicate_count": len(dedup_log), "canonical_entry_count": len(canonical), "cited_count": len(id_to_new_num), "uncited_count": len(canonical) - len(id_to_new_num), "dangling_citation_count": len(dangling_keys)},
        "deduplication_log": dedup_log, "numbering_sync_map": numbering_sync_map, "formatted_bibliography": formatted_bib,
        "updated_manuscript_text": updated_ms_text, "orphan_citations": dangling_keys, "uncited_entries": uncited_entries,
        "anomalies": anomalies, "dangling_keys": dangling_keys, "canonical_entries": canonical,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse, deduplicate, renumber, and format citations.")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--style", default="gbt7714_2015_numeric")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    rep = analyze_manuscript_and_library(in_dir, style=args.style, case_json_path=discover_case_json(args.case_json, in_dir), allow_recursive=allow_rec)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep["library_summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
