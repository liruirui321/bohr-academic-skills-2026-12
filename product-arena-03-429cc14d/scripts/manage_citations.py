#!/usr/bin/env python3
"""
Deterministic bibliography parser (BibTeX/RIS/CSL-JSON/EndNote/CNKI/plain),
explainable deduplicator, multi-style body-bibliography syncer, and claim-level
consistency auditor for product-arena-03-429cc14d. Zero external dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

TYPE_MAP_GBT = {
    "article": "[J]", "journal": "[J]", "jour": "[J]", "article-journal": "[J]",
    "inproceedings": "[C]", "conference": "[C]", "conf": "[C]", "paper-conference": "[C]",
    "book": "[M]", "phdthesis": "[D]", "mastersthesis": "[D]", "thesis": "[D]",
    "techreport": "[R]", "report": "[R]", "patent": "[P]",
    "misc": "[EB/OL]", "online": "[EB/OL]", "elec": "[EB/OL]",
}
NUMERIC_CITE_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
TEX_CITE_RE = re.compile(r"\\(?:cite[pt]?|textcite|parencite|autocite)\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\}")
PANDOC_CITE_RE = re.compile(r"\[((?:@[A-Za-z0-9_.:-]+(?:\s*;\s*)?)+)\]")
AUTHOR_YEAR_RE = re.compile(r"\(([A-Z\u4e00-\u9fff][^()]{1,120}?,\s*(?:19|20)\d{2}[a-z]?(?:\s*;\s*[A-Z\u4e00-\u9fff][^()]{1,120}?,\s*(?:19|20)\d{2}[a-z]?)*)\)")
VALID_DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
RIS_FIELD_MAP = {"TI": "title", "T1": "title", "JO": "venue", "JF": "venue", "T2": "venue", "VL": "volume", "IS": "number", "DO": "doi", "AB": "abstract", "ID": "raw_id"}
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv", "node_modules"}
REF_SEC_RE = re.compile(r"(?m)^(?:#{1,3}\s*(?:References|Bibliography|参考文献)\s*$|\\begin\{thebibliography\}|References\s*\n[-=]{3,}\s*$)")
STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "into", "using", "based", "study", "paper", "results", "method", "under", "over"}


def _is_hidden(path: Path, root: Path | None = None) -> bool:
    try: parts = path.relative_to(root).parts if (root and path.is_relative_to(root)) else path.parts
    except ValueError: parts = path.parts
    return any(p in SKIP_DIRS or (p.startswith(".") and p not in (".", "..")) for p in parts)


def _has_visible_files(d: Path) -> bool:
    return d.is_dir() and any(p.is_file() and not _is_hidden(p, d) for p in d.rglob("*"))


def _load_json_dict(path: Path | None) -> tuple[dict[str, Any], str | None]:
    if not path or not path.is_file(): return {}, None
    try: raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc: return {}, f"Corrupt/unreadable {path.name}: {exc}"
    return (raw, None) if isinstance(raw, dict) else ({}, f"Expected JSON object in {path.name}, got {type(raw).__name__}")


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    if explicit and Path(explicit).is_dir(): return Path(explicit).resolve(), True
    if case_json and Path(case_json).is_file(): return Path(case_json).resolve().parent, True
    cwd = Path.cwd()
    for cand in (Path("/input"), Path("/app/input"), cwd / "input", cwd / "materials"):
        if _has_visible_files(cand): return cand.resolve(), True
    return cwd.resolve(), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands = ([Path(explicit)] if explicit else []) + ([input_dir / "case.json"] if input_dir else []) + [
        Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("materials/case.json"), Path("case.json"),
    ]
    for c in cands:
        if c.is_file(): return c.resolve()
    if input_dir and input_dir.is_dir():
        if hits := sorted(p for p in input_dir.rglob("case.json") if not _is_hidden(p, input_dir)): return hits[0].resolve()
    return None


def norm_text(s: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", re.sub(r"\$_\{?([^}$]+)\}?\$", r"\1", s or "").lower()).strip()


def clean_bib_braces(s: str) -> str:
    """Strip BibTeX grouping braces outside $...$ math spans while preserving {Cu$_{2}$O}."""
    out, in_math, i = [], False, 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            out.append(s[i : i + 2]); i += 2; continue
        if s[i] == "$":
            in_math = not in_math
        if s[i] == "$" or in_math or s[i] not in "{}":
            out.append(s[i])
        i += 1
    return re.sub(r"\s+", " ", "".join(out)).strip()


def clean_dots(s: str) -> str:
    return re.sub(r"(?<!\.)\.\.(?!\.)", ".", re.sub(r"\s+", " ", s)).strip()


def norm_doi(doi: str) -> str:
    return re.sub(r"^doi:\s*", "", re.sub(r"^https?://(?:dx\.)?doi\.org/", "", (doi or "").strip().lower())).strip()


def title_tokens(title: str) -> set[str]:
    return {t for t in norm_text(title).split() if len(t) > 1}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def split_authors(authors: Any) -> list[str]:
    if isinstance(authors, list): return [str(a).strip() for a in authors if str(a).strip()]
    txt = str(authors or "").strip()
    if " and " in txt: return [p.strip() for p in re.split(r"\s+and\s+", txt) if p.strip()]
    return [p.strip() for p in txt.split(";") if p.strip()] if ";" in txt else ([txt] if txt else [])


def extract_surname(author: str) -> str:
    a = author.strip()
    if "," in a: return norm_text(a.split(",")[0])
    parts = norm_text(a).split()
    return parts[-1] if parts else ""


def first_author_surname(authors: Any) -> str:
    return extract_surname(lst[0]) if (lst := split_authors(authors)) else ""


def _make_entry(raw_id: str, **kw: Any) -> dict[str, Any]:
    return {
        "raw_id": raw_id, "entry_type": str(kw.get("entry_type", "article")).lower() or "article",
        "title": clean_bib_braces(str(kw.get("title", ""))), "authors": str(kw.get("authors", "")),
        "year": str(kw.get("year", "")).strip(), "venue": str(kw.get("venue", "")).strip(),
        "volume": str(kw.get("volume", "")).strip(), "number": str(kw.get("number", "")).strip(),
        "pages": str(kw.get("pages", "")).strip(), "doi": norm_doi(str(kw.get("doi", ""))),
        "arxiv_id": str(kw.get("arxiv_id", "")).strip(), "abstract": str(kw.get("abstract", "")).strip(),
        "source_file": str(kw.get("source_file", "")), "source_format": str(kw.get("source_format", "")),
    }


def _read_balanced(text: str, start: int, open_ch: str, close_ch: str) -> tuple[str, int]:
    depth, i = 1, start
    while i < len(text) and depth > 0:
        if text[i] == "\\" and i + 1 < len(text): i += 2; continue
        depth += 1 if text[i] == open_ch else (-1 if text[i] == close_ch else 0); i += 1
    return (text[start : i - 1] if depth == 0 else text[start:]), i


def _parse_bib_fields(body: str, macros: dict[str, str]) -> dict[str, str]:
    fields, i, n = {}, 0, len(body)
    while i < n:
        while i < n and body[i] in " \t\r\n,": i += 1
        if not (m := re.match(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*", body[i:])): break
        fk, i, parts = m.group(1).lower(), i + m.end(), []
        while i < n:
            while i < n and body[i] in " \t\r\n": i += 1
            if i >= n: break
            if body[i] == "{": val, i = _read_balanced(body, i + 1, "{", "}"); parts.append(val)
            elif body[i] == '"':
                j = i + 1
                while j < n and not (body[j] == '"' and body[j - 1] != "\\"): j += 1
                parts.append(body[i + 1 : j]); i = j + 1
            else:
                if not (vm := re.match(r"([A-Za-z0-9_.:/-]+)", body[i:])): break
                parts.append(macros.get(vm.group(1).lower(), vm.group(1))); i += vm.end()
            while i < n and body[i] in " \t\r\n": i += 1
            if i < n and body[i] == "#": i += 1; continue
            break
        raw_val = re.sub(r"\s+", " ", "".join(parts)).strip()
        fields[fk] = raw_val if fk in ("title", "booktitle") else clean_bib_braces(raw_val)
    return fields


def parse_bibtex(text: str, source_file: str) -> list[dict[str, Any]]:
    entries, macros, pos, at_re = [], {}, 0, re.compile(r"@([A-Za-z]+)\s*([{(])")
    while pos < len(text) and (m := at_re.search(text, pos)):
        etype, open_ch = m.group(1).lower(), m.group(2)
        block, pos = _read_balanced(text, m.end(), open_ch, "}" if open_ch == "{" else ")")
        if etype in ("comment", "preamble"): continue
        if etype == "string": macros.update(_parse_bib_fields(block, macros)); continue
        if "," not in block: continue
        key, body = block.split(",", 1)
        if not key.strip(): continue
        f = _parse_bib_fields(body, macros)
        entries.append(_make_entry(
            key.strip(), entry_type=etype, title=f.get("title", ""), authors=f.get("author", ""), year=f.get("year", ""),
            venue=f.get("journal") or f.get("booktitle") or f.get("publisher") or "", volume=f.get("volume", ""),
            number=f.get("number", ""), pages=f.get("pages", ""), doi=f.get("doi", ""), arxiv_id=f.get("eprint", ""),
            abstract=f.get("abstract", ""), source_file=source_file, source_format="bibtex",
        ))
    return entries


def parse_ris(text: str, source_file: str) -> list[dict[str, Any]]:
    entries, cur, authors, last_tag, idx = [], {}, [], "", 0
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line)
        if not m:
            if cur and line.strip() and last_tag:
                cont = line.strip()
                if last_tag in ("AU", "A1") and authors: authors[-1] = f"{authors[-1]} {cont}"
                elif last_tag in RIS_FIELD_MAP:
                    fld = RIS_FIELD_MAP[last_tag]; cur[fld] = f"{cur.get(fld, '')} {cont}".strip()
            continue
        tag, val = m.group(1), m.group(2).strip(); last_tag = tag
        if tag == "TY": cur, authors = {"entry_type": val.lower()}, []
        elif tag == "ER":
            idx += 1
            entries.append(_make_entry(cur.pop("raw_id", f"RIS-{idx}"), authors=" and ".join(authors), source_file=source_file, source_format="ris", **cur))
            cur, authors, last_tag = {}, [], ""
        elif cur:
            if tag in ("AU", "A1"): authors.append(val)
            elif tag in ("PY", "Y1"):
                ym = re.search(r"\d{4}", val); cur["year"] = ym.group(0) if ym else val
            elif tag == "SP": cur["pages"] = val
            elif tag == "EP" and cur.get("pages"): cur["pages"] = f"{cur['pages']}-{val}"
            elif tag in RIS_FIELD_MAP:
                fld = RIS_FIELD_MAP[tag]
                cur.setdefault(fld, val) if fld == "venue" else cur.__setitem__(fld, val)
    return entries


def parse_endnote(text: str, source_file: str) -> list[dict[str, Any]]:
    """Parse EndNote tagged (.enw) or CNKI RefWorks/NoteExpress exports."""
    entries, cur, authors, idx = [], {}, [], 0
    enw_map = {"%0": "entry_type", "%T": "title", "%J": "venue", "%B": "venue", "%D": "year", "%V": "volume", "%N": "number", "%P": "pages", "%R": "doi", "%X": "abstract"}
    cnki_map = {"RT": "entry_type", "T1": "title", "JF": "venue", "JO": "venue", "YR": "year", "VO": "volume", "IS": "number", "OP": "pages", "DO": "doi", "AB": "abstract"}
    for raw in text.splitlines() + [""]:
        s = raw.strip()
        if not s:
            if cur or authors:
                idx += 1
                entries.append(_make_entry(cur.pop("raw_id", f"ENW-{idx}"), authors=" and ".join(authors), source_file=source_file, source_format="endnote_cnki", **cur))
                cur, authors = {}, []
            continue
        if len(s) >= 2 and s[0] == "%" and s[1] in "0ATJBDVNPRX":
            tag, val = s[:2], s[2:].strip()
            if tag == "%A": authors.append(val)
            elif tag in enw_map: cur[enw_map[tag]] = val
        elif cm := re.match(r"^([A-Z0-9]{2})\s+(.+)$", s):
            tag, val = cm.group(1), cm.group(2).strip()
            if tag == "A1": authors.append(val)
            elif tag in cnki_map: cur[cnki_map[tag]] = val
    return entries


def parse_csl_json(text: str, source_file: str) -> tuple[list[dict[str, Any]], bool]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [], True
    items = data if isinstance(data, list) else (data.get("references") or data.get("items") or []) if isinstance(data, dict) else []
    if not isinstance(items, list):
        return [], False
    entries: list[dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict) or not (item.get("title") or item.get("id")):
            continue
        auth_raw = item.get("author") or item.get("authors") or []
        auth_str = " and ".join(f"{a.get('family', '')}, {a.get('given', '')}".strip(", ") if isinstance(a, dict) else str(a) for a in auth_raw if a) if isinstance(auth_raw, list) else str(auth_raw)
        dp = ((item.get("issued") or {}).get("date-parts") or [[]])[0] if isinstance(item.get("issued"), dict) else []
        entries.append(_make_entry(
            str(item.get("id") or item.get("key") or f"JSON-{idx}"), entry_type=item.get("type") or item.get("entry_type") or "article",
            title=item.get("title", ""), authors=auth_str, year=item.get("year") or (dp[0] if dp else ""),
            venue=item.get("container-title") or item.get("journal") or item.get("venue") or "",
            volume=item.get("volume", ""), number=item.get("issue") or item.get("number") or "",
            pages=item.get("page") or item.get("pages") or "", doi=item.get("DOI") or item.get("doi") or "",
            arxiv_id=item.get("arxiv_id", ""), abstract=item.get("abstract", ""), source_file=source_file, source_format="csl_json",
        ))
    return entries, False


def parse_plain_refs(text: str, source_file: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        if not (line := re.sub(r"^\s*(?:\[\d+\]|\d+\.)\s*", "", raw).strip()): continue
        doi_m = re.search(r"(?:doi:\s*|https?://(?:dx\.)?doi\.org/)(10\.\d{4,9}/\S+)", line, re.I)
        doi, body = (doi_m.group(1).rstrip(".,;"), line[: doi_m.start()].strip(" .")) if doi_m else ("", line)
        ym = re.search(r"\((\d{4})\)\.\s*(.+)$", body)
        authors, year, rest = (body[: ym.start()].strip(" ,."), ym.group(1), ym.group(2)) if ym else ("", "", body)
        parts = [p.strip() for p in rest.split(". ") if p.strip()]
        title, venue_part = (parts[0].rstrip(".") if parts else rest), (parts[1] if len(parts) > 1 else "")
        vm = re.match(r"^(.+?),\s*(\d+)(?:\((\d+)\))?(?::\s*([\d\-–]+))?$", venue_part)
        venue, vol, num, pages = (vm.group(1).strip(), vm.group(2), vm.group(3) or "", vm.group(4) or "") if vm else (venue_part, "", "", "")
        surname = extract_surname(split_authors(authors)[0]) if authors else f"plain{idx}"
        entries.append(_make_entry(f"{surname}{year or idx}", title=title, authors=authors, year=year, venue=venue, volume=vol, number=num, pages=pages, doi=doi, source_file=source_file, source_format="plain_text"))
    return entries


def _read_docx_text(path: Path) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" in zf.namelist():
                root = ET.fromstring(zf.read("word/document.xml"))
                return "\n".join(t for p in root.findall(f".//{w_ns}p") if (t := "".join((x.text or "") for x in p.findall(f".//{w_ns}t")).strip()))
    except Exception: return ""
    return ""


def deduplicate_entries(raw_entries: list[dict[str, Any]], threshold: float = 0.85) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    canonical, dedup_log = [], []
    is_pre = lambda e: any(x in (e.get("venue") or "").lower() for x in ("arxiv", "biorxiv", "medrxiv")) or bool(e.get("arxiv_id"))
    for entry in raw_entries:
        keeper, tier, reason = None, "", ""
        edoi, earxiv = norm_doi(entry.get("doi", "")), str(entry.get("arxiv_id", "")).strip().lower()
        etok, eauth, eyear = title_tokens(entry.get("title", "")), first_author_surname(entry.get("authors", "")), str(entry.get("year", "")).strip()
        for k in canonical:
            kdoi, karxiv = norm_doi(k.get("doi", "")), str(k.get("arxiv_id", "")).strip().lower()
            if edoi and kdoi and edoi != kdoi:
                continue
            if edoi and kdoi and edoi == kdoi:
                keeper, tier, reason = k, ("preprint_to_published_upgrade" if is_pre(k) != is_pre(entry) else "exact_doi"), f"Exact DOI match ({edoi})"; break
            if earxiv and karxiv and earxiv == karxiv:
                keeper, tier, reason = k, "exact_arxiv_or_pmid", f"Exact arXiv ID match ({earxiv})"; break
            sim, kauth, kyear = jaccard(etok, title_tokens(k.get("title", ""))), first_author_surname(k.get("authors", "")), str(k.get("year", "")).strip()
            if sim >= threshold and (not eauth or not kauth or eauth == kauth):
                ydiff = abs(int(eyear) - int(kyear)) if (eyear.isdigit() and kyear.isdigit()) else 0
                if ydiff <= 2 or is_pre(k) != is_pre(entry):
                    keeper, tier, reason = k, ("preprint_to_published_upgrade" if is_pre(k) != is_pre(entry) else "normalized_title_and_first_author"), f"Title Jaccard={sim:.2f}, author={eauth or 'N/A'}, year_diff={ydiff}"; break
        if keeper is not None:
            if is_pre(keeper) and not is_pre(entry) and entry.get("venue"):
                for fld in ("venue", "volume", "number", "pages", "year", "entry_type"):
                    if entry.get(fld): keeper[fld] = entry[fld]
            for fld in ("doi", "arxiv_id", "volume", "number", "pages", "venue", "year", "authors", "abstract"):
                if not keeper.get(fld) and entry.get(fld): keeper[fld] = entry[fld]
            keeper.setdefault("aliases", []).append(entry["raw_id"])
            dedup_log.append({"kept_id": keeper["raw_id"], "merged_from_ids": [entry["raw_id"]], "match_tier": tier, "merge_reason": reason})
        else:
            item = dict(entry); item["aliases"] = [entry["raw_id"]]; canonical.append(item)
    return canonical, dedup_log


def format_variants_for_entry(entry: dict[str, Any], number: int) -> dict[str, str]:
    araw = split_authors(entry.get("authors", ""))
    acomma = ", ".join(araw) if araw else "Unknown Author"
    aapa = " & ".join(araw) if len(araw) == 2 else acomma
    title = clean_bib_braces(str(entry.get("title", "")).strip()) or "Untitled"
    etype, venue, year = str(entry.get("entry_type", "article")).lower(), str(entry.get("venue", "")).strip(), str(entry.get("year", "")).strip() or "n.d."
    tcode = TYPE_MAP_GBT.get(etype, "[J]")
    vol, num, pages, doi = str(entry.get("volume", "")).strip(), str(entry.get("number", "")).strip(), str(entry.get("pages", "")).strip(), norm_doi(entry.get("doi", ""))

    vol_part = f"{vol}({num})" if (vol and num) else (vol or (f"({num})" if num else ""))
    loc = ", ".join(p for p in (venue, year, vol_part) if p) + (f": {pages}" if pages else "")
    gbt = clean_dots(f"[{number}] {acomma.rstrip('.')}. {title.rstrip('.')}{tcode}. {loc}" + (f". DOI: {doi}." if doi else "."))
    apa = clean_dots(f"{aapa.rstrip('.')} ({year}). {title.rstrip('.')}. {venue}" + (f", {vol}" + (f"({num})" if num else "") if vol else "") + (f", {pages}" if pages else "") + "." + (f" https://doi.org/{doi}" if doi else ""))
    ieee = clean_dots(", ".join(p for p in [f'[{number}] {acomma}, "{title.rstrip(",.")}"', venue, f"vol. {vol}" if vol else "", f"no. {num}" if num else "", f"pp. {pages}" if pages else "", year, f"doi: {doi}" if doi else ""] if p) + ".")
    van_loc = (f"{venue}. {year}" if venue else year) + (f";{vol_part}" if vol_part else "") + (f":{pages}" if pages else "")
    vancouver = clean_dots(f"{number}. {acomma.rstrip('.')}. {title.rstrip('.')}. {van_loc}." + (f" doi: {doi}" if doi else ""))
    bf = [f"author={{{' and '.join(araw) or acomma}}}", f"title={{{title}}}", f"year={{{year}}}"] + [f"{k}={{{v}}}" for k, v in (("journal", venue), ("volume", vol), ("pages", pages), ("doi", doi)) if v]
    bibtex = f"@{etype if etype in TYPE_MAP_GBT else 'article'}{{{entry['raw_id']}, " + ", ".join(bf) + "}"
    return {"gbt7714_2015_numeric": gbt, "apa_7th_author_year": apa, "ieee_numeric": ieee, "vancouver": vancouver, "bibtex": bibtex}


def expand_numeric_spec(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part.strip())
        if m and int(m.group(1)) <= int(m.group(2)) <= int(m.group(1)) + 50:
            out.extend(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.strip().isdigit():
            out.append(int(part.strip()))
    return out


def format_num_runs(nums: list[int]) -> str:
    ordered = sorted(dict.fromkeys(nums))
    if not ordered:
        return ""
    ranges, start, prev = [], ordered[0], ordered[0]
    for n in ordered[1:] + [None]:
        if n == prev + 1:
            prev = n
        else:
            ranges.append(f"{start}-{prev}" if prev - start >= 2 else (f"{start},{prev}" if prev > start else str(start)))
            if n is not None: start = prev = n
    return "[" + ",".join(ranges) + "]"


def _format_apa_intext(entry: dict[str, Any]) -> str:
    auths = split_authors(entry.get("authors", ""))
    yr = str(entry.get("year", "")).strip() or "n.d."
    surnames = [a.split(",")[0].strip() if "," in a else a.split()[-1] for a in auths if a.strip()]
    if not surnames: return f"({entry['raw_id']}, {yr})"
    if len(surnames) == 1: return f"({surnames[0]}, {yr})"
    if len(surnames) == 2: return f"({surnames[0]} & {surnames[1]}, {yr})"
    return f"({surnames[0]} et al., {yr})"


def _resolve_author_year(expr: str, canonical: list[dict[str, Any]], cited_already: set[str]) -> dict[str, Any] | None:
    m = re.match(r"^(.+?),\s*((?:19|20)\d{2})([a-z]?)$", expr.strip())
    if not m: return None
    auth_part, year = m.group(1).strip(), m.group(2)
    co_m = re.search(r"\s+(?:&|and)\s+([A-Za-z\u4e00-\u9fff-]+)", auth_part)
    co_surname = norm_text(co_m.group(1)) if co_m else ""
    primary = extract_surname(re.split(r"\s+(?:et\s+al\.?|&|and)(?=\s|$)", auth_part, maxsplit=1)[0])
    cands = [
        c for c in canonical
        if str(c.get("year", "")).strip() == year
        and (s := [extract_surname(a) for a in split_authors(c.get("authors", ""))])
        and s[0] == primary and (not co_surname or co_surname in s[1:])
    ]
    uncited = [c for c in cands if c["raw_id"] not in cited_already]
    return (uncited[0] if uncited else cands[0]) if cands else None


def _extract_sentence(text: str, start: int, end: int) -> str:
    left = max(text.rfind(".", 0, start), text.rfind("。", 0, start), text.rfind("\n", 0, start))
    right_cands = [i for i in (text.find(".", end), text.find("。", end), text.find("\n", end)) if i != -1]
    right = min(right_cands) + 1 if right_cands else len(text)
    return re.sub(r"\s+", " ", text[left + 1 : right]).strip()


def _detect_style(explicit_style: str, case_data: dict[str, Any], input_dir: Path) -> str:
    if explicit_style: return explicit_style
    blob = json.dumps(case_data, ensure_ascii=False).lower()
    if (input_dir / "task.md").is_file():
        blob += " " + (input_dir / "task.md").read_text(encoding="utf-8", errors="replace").lower()
    if "apa" in blob: return "apa_7th_author_year"
    if "ieee" in blob: return "ieee_numeric"
    if "vancouver" in blob: return "vancouver"
    if "bibtex" in blob and "gb" not in blob: return "bibtex"
    return "gbt7714_2015_numeric"


def analyze_manuscript_and_library(input_dir: Path, style: str = "", case_json_path: Path | None = None, allow_recursive: bool = True) -> dict[str, Any]:
    case_path = case_json_path or discover_case_json("", input_dir)
    case_data, case_err = _load_json_dict(case_path)
    style = _detect_style(style, case_data, input_dir)

    raw_entries: list[dict[str, Any]] = []
    manuscripts: list[tuple[int, str, str]] = []
    corrupt_files: list[str] = []

    raw_refs = case_data.get("references") or case_data.get("bibliography")
    if isinstance(raw_refs, list):
        for ref in raw_refs:
            if isinstance(ref, dict):
                raw_entries.append(_make_entry(
                    str(ref.get("id") or ref.get("key") or ref.get("ref_id") or f"REF-{len(raw_entries)+1}"),
                    entry_type=ref.get("entry_type") or ref.get("type") or "article", title=ref.get("title", ""),
                    authors=" and ".join(ref["authors"]) if isinstance(ref.get("authors"), list) else ref.get("authors", ""),
                    year=ref.get("year", ""), venue=ref.get("venue") or ref.get("journal") or "",
                    volume=ref.get("volume", ""), number=ref.get("number", ""), pages=ref.get("pages", ""),
                    doi=ref.get("doi", ""), arxiv_id=ref.get("arxiv_id", ""), abstract=ref.get("abstract", ""),
                    source_file="case.json", source_format="json",
                ))

    for p in sorted(input_dir.rglob("*") if allow_recursive else input_dir.iterdir()):
        if not p.is_file() or _is_hidden(p, input_dir) or p.name in ("case.json", "task.md", "result.json"):
            continue
        rel, ext = (p.relative_to(input_dir).as_posix() if p.is_relative_to(input_dir) else p.name), p.suffix.lower()
        if ext not in (".bib", ".ris", ".enw", ".json", ".md", ".tex", ".txt", ".docx"):
            continue
        txt = _read_docx_text(p) if ext == ".docx" else p.read_text(encoding="utf-8", errors="replace")
        if ext == ".bib": raw_entries.extend(parse_bibtex(txt, rel))
        elif ext == ".ris": raw_entries.extend(parse_ris(txt, rel))
        elif ext == ".enw": raw_entries.extend(parse_endnote(txt, rel))
        elif ext == ".json":
            parsed, is_bad = parse_csl_json(txt, rel)
            if is_bad: corrupt_files.append(f"Corrupt JSON: {rel}")
            raw_entries.extend(parsed)
        elif ext == ".txt" and ("ref" in p.name.lower() or "bib" in p.name.lower() or re.match(r"^\s*\[\d+\]\s+[A-Z]", txt)):
            raw_entries.extend(parse_plain_refs(txt, rel))
        elif ext == ".txt" and ("cnki" in p.name.lower() or (re.search(r"(?m)^RT\s+", txt) and re.search(r"(?m)^T1\s+", txt))):
            raw_entries.extend(parse_endnote(txt, rel))
        elif "bib" not in p.name.lower() and txt.strip():
            prio = 0 if any(k in p.name.lower() for k in ("manuscript", "paper", "draft", "article")) else 1
            manuscripts.append((prio, rel, txt))

    if isinstance(case_data.get("manuscript_text"), str) and case_data["manuscript_text"].strip():
        manuscripts.insert(0, (-1, "case.json:manuscript_text", case_data["manuscript_text"]))
    manuscripts.sort(key=lambda x: (x[0], x[1]))

    canonical, dedup_log = deduplicate_entries(raw_entries)
    seen_raw_ids: dict[str, int] = {}
    conflicting_keys: list[tuple[str, str]] = []
    alias_to_canon: dict[str, dict[str, Any]] = {}
    for idx, c in enumerate(canonical, start=1):
        c["initial_index"] = idx
        orig_id = c["raw_id"]
        cnt = seen_raw_ids.get(orig_id, 0) + 1
        seen_raw_ids[orig_id] = cnt
        if cnt > 1:
            disambig = f"{orig_id}__dup{cnt}"
            c["original_key"], c["raw_id"] = orig_id, disambig
            alias_to_canon[disambig] = c
            conflicting_keys.append((orig_id, disambig))
        for a in c.get("aliases", [orig_id]):
            alias_to_canon.setdefault(a, c)

    full_ms = manuscripts[0][2] if manuscripts else ""
    ref_split = REF_SEC_RE.search(full_ms)
    ms_text, ms_tail = (full_ms[:ref_split.start()], full_ms[ref_split.start():]) if ref_split else (full_ms, "")

    max_plausible_num = max(len(canonical) * 2, len(raw_entries) * 2, 30)
    tokens: list[tuple[int, int, str, Any]] = []
    for regex, kind, fn in (
        (TEX_CITE_RE, "keys", lambda g: [x.strip() for x in g.split(",") if x.strip()]),
        (PANDOC_CITE_RE, "keys", lambda g: [x.strip().lstrip("@") for x in g.split(";") if x.strip()]),
        (AUTHOR_YEAR_RE, "ay", lambda g: [x.strip() for x in g.split(";") if x.strip()]),
        (NUMERIC_CITE_RE, "num", expand_numeric_spec),
    ):
        for m in regex.finditer(ms_text):
            items = fn(m.group(1))
            if kind == "num" and (not items or any(n <= 0 or n > 1900 for n in items)): continue
            tokens.append((m.start(), m.end(), kind, items))
    tokens.sort(key=lambda t: (t[0], t[1]))

    appearance_order, dangling_keys, span_resolutions = [], [], []
    for start, end, kind, payload in tokens:
        matched_ids, missing_ids = [], []
        for item in payload:
            hit_id = None
            if kind == "keys" and item in alias_to_canon: hit_id = alias_to_canon[item]["raw_id"]
            elif kind == "ay" and (hit := _resolve_author_year(item, canonical, set(appearance_order))): hit_id = hit["raw_id"]
            elif kind == "num" and 1 <= item <= len(canonical): hit_id = canonical[item - 1]["raw_id"]
            if hit_id:
                matched_ids.append(hit_id)
                if hit_id not in appearance_order: appearance_order.append(hit_id)
            else:
                dk = f"[{item}]" if kind == "num" else str(item)
                missing_ids.append(dk)
                if dk not in dangling_keys: dangling_keys.append(dk)
        span_resolutions.append((start, end, matched_ids, missing_ids))

    id_to_new_num, canon_by_id, claim_sentences, pieces, cursor = {cid: n for n, cid in enumerate(appearance_order, start=1)}, {c["raw_id"]: c for c in canonical}, {}, [], 0
    for start, end, matched_ids, missing_ids in span_resolutions:
        if start < cursor: continue
        sent = _extract_sentence(ms_text, start, end)
        for cid in matched_ids: claim_sentences.setdefault(cid, sent)
        pieces.append(ms_text[cursor:start])
        if style == "apa_7th_author_year": rep_parts = [_format_apa_intext(canon_by_id[cid]) for cid in matched_ids if cid in canon_by_id]
        elif style == "bibtex": rep_parts = [f"\\cite{{{','.join(matched_ids)}}}"] if matched_ids else []
        else: rep_parts = [format_num_runs([id_to_new_num[cid] for cid in matched_ids if cid in id_to_new_num])] if any(cid in id_to_new_num for cid in matched_ids) else []
        rep_parts += [f"[UNRESOLVED:{str(m).strip('[]')}]" for m in missing_ids]
        pieces.append(" ".join(rep_parts) if rep_parts else ms_text[start:end])
        cursor = end
    updated_ms_text = ("".join(pieces) + ms_text[cursor:]).strip() if full_ms else ""

    numbering_sync_map = [{"canonical_id": c["raw_id"], "aliases": c.get("aliases", [c["raw_id"]]), "initial_index": c["initial_index"], "new_number": id_to_new_num.get(c["raw_id"]), "cited_in_manuscript": c["raw_id"] in id_to_new_num} for c in canonical]
    if style == "apa_7th_author_year":
        ordered_canon = sorted(canonical, key=lambda c: (0 if c["raw_id"] in id_to_new_num else 1, first_author_surname(c.get("authors", "")), str(c.get("year", ""))))
    else:
        ordered_canon = sorted(canonical, key=lambda c: (0, id_to_new_num[c["raw_id"]]) if c["raw_id"] in id_to_new_num else (1, c["initial_index"]))
    formatted_bib = []
    for idx, c in enumerate(ordered_canon, start=1):
        num = id_to_new_num.get(c["raw_id"], idx)
        variants = format_variants_for_entry(c, num)
        formatted_bib.append({"number": num, "canonical_id": c["raw_id"], "cited": c["raw_id"] in id_to_new_num, "formatted": variants.get(style, variants["gbt7714_2015_numeric"]), "formatted_variants": variants, "doi": c.get("doi", "")})

    anomalies: list[dict[str, Any]] = []
    blocking_anomalies = False
    for c in canonical:
        cid, doi, pages = c["raw_id"], str(c.get("doi", "")).strip(), str(c.get("pages", "")).strip()
        if missing := [f for f in ("title", "authors", "year", "venue") if not str(c.get(f, "")).strip()]:
            anomalies.append({"canonical_id": cid, "issue_type": "missing_metadata", "missing_fields": missing}); blocking_anomalies = True
        if not doi:
            anomalies.append({"canonical_id": cid, "issue_type": "missing_doi", "severity": "info", "detail": "Entry lacks DOI; offline verification uses local metadata."})
        elif not VALID_DOI_RE.match(doi):
            anomalies.append({"canonical_id": cid, "issue_type": "malformed_doi", "detail": f"Malformed DOI '{doi}'."}); blocking_anomalies = True
        if (pm := re.match(r"^(\d+)\s*[-–]\s*(\d+)$", pages)) and int(pm.group(2)) < int(pm.group(1)):
            anomalies.append({"canonical_id": cid, "issue_type": "malformed_pages", "detail": f"Inverted page range '{pages}'."}); blocking_anomalies = True
    for dk in dangling_keys:
        anomalies.append({"canonical_id": dk, "issue_type": "dangling_citation", "detail": f"Citation key '{dk}' has no matching library entry."}); blocking_anomalies = True
    for orig_k, disambig in conflicting_keys:
        anomalies.append({"canonical_id": disambig, "issue_type": "conflicting_duplicate_key", "detail": f"Unmerged distinct entry shares BibTeX key '{orig_k}'; disambiguated as '{disambig}'."}); blocking_anomalies = True
    uncited_entries = [c["raw_id"] for c in canonical if c["raw_id"] not in id_to_new_num]

    anom_by_id: dict[str, set[str]] = {}
    for a in anomalies:
        anom_by_id.setdefault(a["canonical_id"], set()).add(a["issue_type"])
    claims = []
    for i, b in enumerate((x for x in formatted_bib if x["cited"]), start=1):
        cid, issues = b["canonical_id"], anom_by_id.get(b["canonical_id"], set())
        entry = canon_by_id.get(cid, {})
        sent = claim_sentences.get(cid, f"Reference [{b['number']}] ({cid}) checked against local entry.")
        ref_toks = {t for t in norm_text(f"{entry.get('title', '')} {entry.get('abstract', '')} {entry.get('venue', '')}").split() if len(t) > 2 and t not in STOPWORDS}
        sent_toks = {t for t in norm_text(sent).split() if len(t) > 2 and t not in STOPWORDS}
        overlap = sorted(ref_toks & sent_toks)
        if issues & {"malformed_doi", "malformed_pages", "missing_metadata"}:
            st, basis = "weak_or_partial", f"Metadata anomaly for {cid}: {sorted(issues)}."
        elif "missing_doi" in issues and not entry.get("abstract") and entry.get("entry_type") not in ("book", "phdthesis", "mastersthesis"):
            st, basis = "missing_fulltext", f"{cid} lacks DOI/abstract/fulltext for full verification."
        elif overlap or not entry.get("abstract") or len(sent_toks) < 4:
            st, basis = "supported", f"Grounded in local entry {cid}" + (f" (shared terms: {', '.join(overlap[:4])})." if overlap else " metadata.")
        else:
            st, basis = "weak_or_partial", f"Low lexical overlap between sentence and {cid} title/abstract; verify fulltext."
        claims.append({"claim_id": f"C{i}", "claim_text": sent, "citation_keys": [cid], "support_status": st, "evidence_basis": basis})
    claims.extend({"claim_id": f"C-ORPHAN-{i}", "claim_text": f"Orphan citation '{dk}' in manuscript.", "citation_keys": [dk], "support_status": "fabricated_or_unverified", "evidence_basis": "No matching local bibliography record."} for i, dk in enumerate(dangling_keys, start=1))

    uncertainties = [{"issue_type": a["issue_type"], "description": a.get("detail") or f"Missing {a.get('missing_fields')}"} for a in anomalies if a.get("severity") != "info"]
    if case_err: uncertainties.append({"issue_type": "invalid_case_json", "description": case_err})
    for cf in corrupt_files: uncertainties.append({"issue_type": "corrupt_input", "description": cf})

    if case_err and not canonical and not full_ms: status = "failed"
    elif not canonical and not full_ms: status = "cannot_determine"
    elif blocking_anomalies or corrupt_files or not canonical: status = "partial"
    else: status = "success"
    status_reason = (f"Audited {len(raw_entries)} raw entries -> {len(canonical)} canonical ({len(id_to_new_num)} cited, 0 dangling, style={style})." if status == "success"
                     else f"Audited {len(raw_entries)} raw entries with status={status} (dangling={len(dangling_keys)}, uncited={len(uncited_entries)}).")
    return {
        "case_id": case_data.get("case_id", ""), "status": status, "status_reason": status_reason, "citation_style": style,
        "library_summary": {"raw_entry_count": len(raw_entries), "merged_duplicate_count": len(dedup_log), "canonical_entry_count": len(canonical), "cited_count": len(id_to_new_num), "uncited_count": len(uncited_entries), "dangling_citation_count": len(dangling_keys)},
        "deduplication_log": dedup_log, "numbering_sync_map": numbering_sync_map, "formatted_bibliography": formatted_bib,
        "updated_manuscript_text": updated_ms_text, "claim_citation_links": claims, "anomalies": anomalies,
        "dangling_keys": dangling_keys, "orphan_citations": dangling_keys, "uncited_entries": uncited_entries,
        "canonical_entries": canonical, "uncertainties": uncertainties,
    }


def emit_result_files(rep: dict[str, Any], case_data: dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    evidence = [{"element_id": f"EV-{i}", "source_document_id": str(c.get("source_file", "refs.bib")), "locator": str(c.get("raw_id", f"R{i}")), "verbatim_excerpt": str(c.get("title") or c.get("raw_id") or "")} for i, c in enumerate(rep.get("canonical_entries", [])[:5], start=1) if (c.get("title") or c.get("raw_id"))] or [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "case_id", "verbatim_excerpt": str(rep.get("case_id") or "audit")}]
    res_obj: dict[str, Any] = {
        "case_id": rep.get("case_id") or case_data.get("case_id", ""), "status": rep["status"], "status_reason": rep["status_reason"],
        "result": {k: rep[k] for k in ("library_summary", "deduplication_log", "numbering_sync_map", "claim_citation_links", "formatted_bibliography", "updated_manuscript_text")} | {"anomalies_and_fabricated_checks": rep["anomalies"]},
        "evidence": evidence, "uncertainties": rep["uncertainties"],
    }
    for k, spec in (case_data.get("output_contract") or {}).items():
        if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value") and str(spec["value"]) != "result.json":
            target = out_dir / str(spec["value"]); target.parent.mkdir(parents=True, exist_ok=True)
            ms_body = REF_SEC_RE.split(rep["updated_manuscript_text"], maxsplit=1)[0].strip()
            content = "\n".join(b["formatted_variants"]["bibtex"] for b in rep["formatted_bibliography"]) + "\n" if target.suffix == ".bib" else ms_body + "\n\n## References\n" + "\n".join(b["formatted"] for b in rep["formatted_bibliography"]) + "\n"
            target.write_text(content, encoding="utf-8")
        elif k not in res_obj and k not in ("result.json", "result_json") and not (isinstance(spec, dict) and spec.get("type") == "path"):
            res_obj[k] = res_obj["result"].get(k, res_obj["result"])
    res_p = out_dir / "result.json"
    res_p.write_text(json.dumps(res_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return res_p


def main() -> int:
    ap = argparse.ArgumentParser(description="Parse, deduplicate, renumber, and format citations.")
    for flg in ("--input-dir", "--case-json", "--style", "--out", "--out-dir"): ap.add_argument(flg, default="")
    ap.add_argument("--emit-result", action="store_true"); args = ap.parse_args()
    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    case_path = discover_case_json(args.case_json, in_dir)
    rep = analyze_manuscript_and_library(in_dir, style=args.style, case_json_path=case_path, allow_recursive=allow_rec)
    out_path = Path(args.out) if args.out else (Path("/app/work/citation_audit.json") if Path("/app").exists() else Path("work/citation_audit.json"))
    out_path.parent.mkdir(parents=True, exist_ok=True); out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.emit_result:
        case_data, _ = _load_json_dict(case_path)
        emit_result_files(rep, case_data, Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else Path("output")))
    print(json.dumps(rep["library_summary"], ensure_ascii=False)); return 0


if __name__ == "__main__": raise SystemExit(main())
