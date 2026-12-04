#!/usr/bin/env python3
"""
Deterministic bibliography parser, explainable deduplicator, sequential renumberer,
and formatter for product-arena-03-429cc14d (Citation & Reference Management).

Zero third-party Python dependencies (Python 3.9+ stdlib).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

TYPE_MAP_GBT = {
    "article": "[J]",
    "journal": "[J]",
    "jour": "[J]",
    "inproceedings": "[C]",
    "conference": "[C]",
    "conf": "[C]",
    "book": "[M]",
    "phdthesis": "[D]",
    "mastersthesis": "[D]",
    "thesis": "[D]",
    "techreport": "[R]",
    "report": "[R]",
    "patent": "[P]",
    "misc": "[EB/OL]",
    "online": "[EB/OL]",
    "elec": "[EB/OL]",
}

BIB_ENTRY_START_RE = re.compile(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,")
NUMERIC_CITE_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
TEX_CITE_RE = re.compile(r"\\cite[pt]?\*?(?:\[[^\]]*\])?\{([^}]+)\}")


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


def first_author_surname(authors: Any) -> str:
    if isinstance(authors, list) and authors:
        first = str(authors[0])
    else:
        first = str(authors or "").split(" and ")[0].split(";")[0]
    first = first.strip()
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
        entries.append(
            {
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
            }
        )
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
            cur["authors"] = "; ".join(authors)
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


def deduplicate_entries(raw_entries: list[dict[str, Any]], threshold: float = 0.88) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    canonical: list[dict[str, Any]] = []
    dedup_log: list[dict[str, Any]] = []

    def is_preprint(e: dict[str, Any]) -> bool:
        v = (e.get("venue") or "").lower()
        return "arxiv" in v or "biorxiv" in v or "medrxiv" in v or bool(e.get("arxiv_id"))

    def merge_records(keeper: dict[str, Any], dup: dict[str, Any], tier: str, reason: str) -> None:
        # Upgrade preprint metadata with published venue details if applicable
        if is_preprint(keeper) and not is_preprint(dup) and dup.get("venue"):
            for fld in ("venue", "volume", "number", "pages", "year", "entry_type"):
                if dup.get(fld):
                    keeper[fld] = dup[fld]
        for fld in ("doi", "arxiv_id", "volume", "number", "pages", "venue", "year", "authors"):
            if not keeper.get(fld) and dup.get(fld):
                keeper[fld] = dup[fld]
        keeper.setdefault("aliases", []).append(dup["raw_id"])
        dedup_log.append(
            {
                "kept_id": keeper["raw_id"],
                "merged_from_ids": [dup["raw_id"]],
                "match_tier": tier,
                "merge_reason": reason,
            }
        )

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
            # Anti-false-merge: conflicting non-empty DOIs never merge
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
                # Guard against distinct papers with slightly similar titles in distant years unless preprint->published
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
    authors = str(entry.get("authors", "")).replace(" and ", ", ").strip() or "Unknown Author"
    title = str(entry.get("title", "")).strip() or "Untitled"
    etype = str(entry.get("entry_type", "article")).lower()
    tcode = TYPE_MAP_GBT.get(etype, "[J]")
    venue = str(entry.get("venue", "")).strip()
    year = str(entry.get("year", "")).strip() or "n.d."
    vol = str(entry.get("volume", "")).strip()
    num = str(entry.get("number", "")).strip()
    pages = str(entry.get("pages", "")).strip()
    doi = norm_doi(entry.get("doi", ""))

    vol_part = vol
    if num:
        vol_part = f"{vol}({num})" if vol else f"({num})"
    loc_part = ", ".join(p for p in (venue, year, vol_part) if p)
    if pages:
        loc_part = f"{loc_part}: {pages}" if loc_part else pages
    doi_part = f". DOI: {doi}" if doi else ""
    return f"[{number}] {authors}. {title}{tcode}. {loc_part}{doi_part}."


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


def analyze_manuscript_and_library(input_dir: Path, style: str = "gbt7714_2015_numeric") -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data: dict[str, Any] = {}
    if case_path.exists():
        try:
            case_data = json.loads(case_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case_data = {}

    raw_entries: list[dict[str, Any]] = []
    manuscripts: list[tuple[str, str]] = []

    for ref in case_data.get("references", []) or case_data.get("bibliography", []):
        if isinstance(ref, dict):
            raw_entries.append(
                {
                    "raw_id": str(ref.get("id") or ref.get("key") or ref.get("ref_id") or f"REF-{len(raw_entries)+1}"),
                    "entry_type": str(ref.get("entry_type") or ref.get("type") or "article").lower(),
                    "title": str(ref.get("title", "")),
                    "authors": ", ".join(ref["authors"]) if isinstance(ref.get("authors"), list) else str(ref.get("authors", "")),
                    "year": str(ref.get("year", "")),
                    "venue": str(ref.get("venue") or ref.get("journal") or ""),
                    "volume": str(ref.get("volume", "")),
                    "number": str(ref.get("number", "")),
                    "pages": str(ref.get("pages", "")),
                    "doi": norm_doi(str(ref.get("doi", ""))),
                    "arxiv_id": str(ref.get("arxiv_id", "")),
                    "source_file": "case.json",
                    "source_format": "json",
                }
            )

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        ext = p.suffix.lower()
        txt = p.read_text(encoding="utf-8", errors="replace") if ext in (".bib", ".ris", ".md", ".tex", ".txt") else ""
        if ext == ".bib":
            raw_entries.extend(parse_bibtex(txt, rel))
        elif ext == ".ris":
            raw_entries.extend(parse_ris(txt, rel))
        elif ext in (".md", ".tex", ".txt") and "bib" not in p.name.lower():
            manuscripts.append((rel, txt))

    if isinstance(case_data.get("manuscript_text"), str) and case_data["manuscript_text"].strip():
        manuscripts.insert(0, ("case.json:manuscript_text", case_data["manuscript_text"]))

    canonical, dedup_log = deduplicate_entries(raw_entries)

    # Index canonical entries by alias/key and initial numeric order if present
    alias_to_canon: dict[str, dict[str, Any]] = {}
    for idx, c in enumerate(canonical, start=1):
        c["initial_index"] = idx
        for a in c.get("aliases", [c["raw_id"]]):
            alias_to_canon[a] = c

    # Scan manuscript citations in appearance order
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

    # Also scan numeric citations [1], [1,3] if present and mapped by initial_index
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

    # Assign sequential new numbers
    id_to_new_num: dict[str, int] = {}
    for new_n, cid in enumerate(appearance_order, start=1):
        id_to_new_num[cid] = new_n

    numbering_sync_map: list[dict[str, Any]] = []
    for c in canonical:
        cid = c["raw_id"]
        numbering_sync_map.append(
            {
                "canonical_id": cid,
                "aliases": c.get("aliases", [cid]),
                "initial_index": c["initial_index"],
                "new_number": id_to_new_num.get(cid),
                "cited_in_manuscript": cid in id_to_new_num,
            }
        )

    # Produce formatted bibliography ordered by new_number (cited first, uncited at end)
    ordered_canon = sorted(canonical, key=lambda c: (0, id_to_new_num[c["raw_id"]]) if c["raw_id"] in id_to_new_num else (1, c["initial_index"]))
    formatted_bib: list[dict[str, Any]] = []
    for idx, c in enumerate(ordered_canon, start=1):
        num = id_to_new_num.get(c["raw_id"], idx)
        formatted_bib.append(
            {
                "number": num,
                "canonical_id": c["raw_id"],
                "cited": c["raw_id"] in id_to_new_num,
                "formatted": format_gbt7714(c, num),
                "doi": c.get("doi", ""),
            }
        )

    # Metadata anomalies (missing DOI/year/venue)
    anomalies: list[dict[str, Any]] = []
    for c in canonical:
        missing_fields = [f for f in ("title", "authors", "year", "venue") if not str(c.get(f, "")).strip()]
        if missing_fields:
            anomalies.append({"canonical_id": c["raw_id"], "issue_type": "missing_metadata", "missing_fields": missing_fields})
    for dk in dangling_keys:
        anomalies.append({"canonical_id": dk, "issue_type": "dangling_citation", "detail": f"Citation key {dk} appears in manuscript without library entry."})

    return {
        "case_id": case_data.get("case_id", ""),
        "citation_style": style,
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
        "anomalies": anomalies,
        "dangling_keys": dangling_keys,
        "canonical_entries": canonical,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse, deduplicate, renumber, and format citations.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--style", default="gbt7714_2015_numeric")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    in_dir = Path(args.input_dir)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    rep = analyze_manuscript_and_library(in_dir, style=args.style)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep["library_summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
