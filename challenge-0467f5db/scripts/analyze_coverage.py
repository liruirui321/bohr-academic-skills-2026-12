#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) search coverage & omission analyzer
for challenge-0467f5db (V2).

Capabilities:
  - Auto-discovers /input, /app/input, ./input, or cwd (tolerates missing case.json)
  - Parses JSON (Crossref/EuropePMC/publisher/reference_graph), JSONL, CSV/TSV,
    BibTeX (.bib), RIS (.ris), and PDFs (pdftotext + PyMuPDF fallback)
  - Freezes & deduplicates known-reference denominator with anchor/seed partitioning
  - Aligns search rounds & incremental imports by DOI/PMID/PMCID/arXiv and
    title+author+year keys; detects empty synonym-spinning ("补检空转")
  - Computes PICO/concept faceted query-coverage gap matrix
  - Computes order-independent unique-contribution & marginal-recall per database
  - Quantifies 1-hop backward + forward citation-snowballing vs keyword blindspots
  - Attributes language, date-window, preprint-filter, field, synonym, DB, screening,
    identifier, and incremental-import omissions with root-cause evidence
  - Generates precision-guarded refined search query proposals
"""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s\u4e00-\u9fff]+")
WS_RE = re.compile(r"\s+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
PREPRINT_VENUES = ("arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "research square", "preprint")
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in",
    "into", "is", "it", "of", "on", "or", "that", "the", "this", "to", "using",
    "via", "with", "study", "analysis", "effect", "effects", "based", "toward",
}


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    s = DOI_PREFIX_RE.sub("", str(val).strip())
    return s.lower().strip()


def norm_id(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val)).upper().strip()


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = str(val).lower()
    s = NON_ALNUM_RE.sub(" ", s)
    return WS_RE.sub(" ", s).strip()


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
    if "," in name:
        return norm_title(name.split(",", 1)[0])
    parts = norm_title(name).split()
    return parts[-1] if parts else ""


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, dict) and "date-parts" in val:
        try:
            return int(val["date-parts"][0][0])
        except (IndexError, TypeError, ValueError):
            pass
    m = YEAR_RE.search(str(val))
    return int(m.group(1)) if m else None


def title_jaccard(t1: str, t2: str) -> float:
    s1 = set(norm_title(t1).split())
    s2 = set(norm_title(t2).split())
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def _as_list(val: Any) -> list[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    return [x.strip() for x in re.split(r"[;,|]", str(val)) if x.strip()]


def _bool_flag(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or "").strip().lower() in {"1", "true", "yes", "y"}


def extract_record_fields(raw: dict[str, Any], idx: int, default_prefix: str = "REF") -> dict[str, Any]:
    rid = str(
        raw.get("ref_id")
        or raw.get("id")
        or raw.get("record_id")
        or raw.get("uid")
        or f"{default_prefix}-{idx:03d}"
    )
    raw_title = raw.get("title")
    if isinstance(raw_title, list):
        title = str(raw_title[0]) if raw_title else ""
    else:
        title = str(raw_title or raw.get("paper_title") or raw.get("TI") or raw.get("T1") or "").strip()

    doi = norm_doi(raw.get("doi") or raw.get("DOI") or raw.get("DO"))
    pmid = norm_id(raw.get("pmid") or raw.get("PMID"))
    pmcid = norm_id(raw.get("pmcid") or raw.get("PMCID"))
    arxiv_id = norm_id(raw.get("arxiv_id") or raw.get("arxiv"))
    year = parse_year(
        raw.get("year")
        or raw.get("pub_year")
        or raw.get("published_year")
        or raw.get("issued")
        or raw.get("PY")
    )
    epub_year = parse_year(raw.get("epub_year") or raw.get("online_year") or raw.get("created"))
    surname = first_author_surname(raw.get("authors") or raw.get("author") or raw.get("first_author") or raw.get("AU"))
    status_flag = str(raw.get("record_status") or raw.get("status") or "").lower()
    retracted = _bool_flag(raw.get("retracted")) or ("retract" in status_flag) or ("withdraw" in status_flag)
    unavailable = _bool_flag(raw.get("unavailable_fulltext")) or ("unavailable" in status_flag) or ("paywall" in status_flag)

    tier_str = str(raw.get("tier") or raw.get("priority") or raw.get("role") or "").lower()
    is_anchor = (
        _bool_flag(raw.get("is_anchor"))
        or _bool_flag(raw.get("is_seed"))
        or _bool_flag(raw.get("seed"))
        or tier_str in {"anchor", "seed", "core", "landmark"}
    )

    venue = str(raw.get("venue") or raw.get("journal") or raw.get("container-title") or raw.get("JO") or "")
    if isinstance(raw.get("container-title"), list):
        venue = str(raw["container-title"][0]) if raw["container-title"] else ""
    pub_type = str(raw.get("pub_type") or raw.get("publication_type") or raw.get("type") or "").lower()
    is_preprint = (
        _bool_flag(raw.get("is_preprint"))
        or "preprint" in pub_type
        or bool(arxiv_id)
        or doi.startswith(("10.1101/", "10.48550/arxiv", "10.21203/"))
        or any(pv in venue.lower() for pv in PREPRINT_VENUES)
    )

    lang = str(raw.get("language") or raw.get("lang") or raw.get("LA") or "").strip().lower()
    if not lang and CJK_RE.search(title):
        lang = "zh"
    elif not lang:
        lang = "en"

    abstract = str(raw.get("abstract") or raw.get("AB") or "").strip()
    keywords = _as_list(raw.get("keywords") or raw.get("mesh_terms") or raw.get("KW"))
    facets = raw.get("facets") or raw.get("pico") or raw.get("concepts") or []
    if isinstance(facets, dict):
        facet_list = [f"{k}:{v}" for k, v in facets.items() if v]
    else:
        facet_list = _as_list(facets)

    indexed_in = _as_list(raw.get("indexed_in") or raw.get("source_db") or raw.get("source") or raw.get("databases"))
    backward_refs = _as_list(raw.get("references") or raw.get("backward_refs") or raw.get("cites"))
    forward_cites = _as_list(raw.get("cited_by") or raw.get("forward_citations") or raw.get("citations"))

    return {
        "ref_id": rid,
        "title": title,
        "norm_title": norm_title(title),
        "abstract": abstract,
        "keywords": keywords,
        "facets": facet_list,
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "arxiv_id": arxiv_id,
        "year": year,
        "epub_year": epub_year,
        "first_author_surname": surname,
        "language": lang,
        "venue": venue,
        "is_preprint": is_preprint,
        "is_anchor": is_anchor,
        "retracted": retracted,
        "unavailable_fulltext": unavailable,
        "source": str(raw.get("source") or raw.get("source_db") or venue or ""),
        "indexed_in": [s.lower() for s in indexed_in],
        "backward_refs": backward_refs,
        "forward_cites": forward_cites,
        "raw": raw,
    }


def load_tabular_records(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.DictReader(fh, delimiter=delim):
            rows.append(dict(row))
    return rows


def load_bib_records(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    entries = re.split(r"(?m)^(?=@\w+\s*\{)", text)
    out: list[dict[str, Any]] = []
    for ent in entries:
        ent = ent.strip()
        if not ent.startswith("@"):
            continue
        m_head = re.match(r"@\w+\s*\{\s*([^,\s]+)\s*,", ent)
        rec: dict[str, Any] = {"ref_id": m_head.group(1)} if m_head else {}
        for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d{4}))", ent, re.S):
            k = fm.group(1).lower()
            v = (fm.group(2) or fm.group(3) or fm.group(4) or "").strip()
            rec[k] = re.sub(r"\s+", " ", v)
        if rec:
            out.append(rec)
    return out


def load_ris_records(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    authors: list[str] = []
    kws: list[str] = []
    for raw_ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", raw_ln)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            if authors:
                cur["authors"] = authors
            if kws:
                cur["keywords"] = kws
            if cur:
                out.append(cur)
            cur, authors, kws = {}, [], []
        elif tag in {"TI", "T1"}:
            cur["title"] = val
        elif tag in {"AU", "A1"}:
            authors.append(val)
        elif tag in {"PY", "Y1"}:
            cur["year"] = val
        elif tag == "DO":
            cur["doi"] = val
        elif tag == "AB":
            cur["abstract"] = val
        elif tag == "KW":
            kws.append(val)
        elif tag == "LA":
            cur["language"] = val
        elif tag in {"JO", "JF", "T2"}:
            cur["venue"] = val
        elif tag == "ID":
            cur["ref_id"] = val
    if cur:
        out.append(cur)
    return out


def extract_pdf_snippet(pdf_path: Path, max_chars: int = 1500) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    text = ""
    method = "none"
    needs_ocr = False
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                text = proc.stdout.strip()
                method = "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    if len(re.sub(r"\s+", "", text)) < 30:
        try:
            fitz = importlib.import_module("fitz")
            doc = fitz.open(str(pdf_path))
            fitz_txt = "\n".join((p.get_text("text") or "") for p in doc).strip()
            doc.close()
            if len(fitz_txt) > len(text):
                text = fitz_txt
                method = "pymupdf"
        except Exception:
            pass
    if len(re.sub(r"\s+", "", text)) < 30:
        needs_ocr = True
    return {
        "filename": pdf_path.name,
        "size_bytes": pdf_path.stat().st_size,
        "extraction_method": method,
        "needs_ocr": needs_ocr,
        "preview": text[:max_chars],
    }


def match_candidate(cand: dict[str, Any], ref: dict[str, Any], threshold: float = 0.85) -> tuple[str | None, str | None]:
    for id_key, tier in (("doi", "exact_doi"), ("pmid", "exact_pmid"), ("pmcid", "exact_pmcid"), ("arxiv_id", "exact_arxiv")):
        cv, rv = cand.get(id_key, ""), ref.get(id_key, "")
        if cv and rv and cv == rv:
            if cand.get("norm_title") and ref.get("norm_title"):
                sim = title_jaccard(cand["norm_title"], ref["norm_title"])
                if sim < 0.55:
                    return None, f"identifier_conflict:{id_key}={cv}:title_sim={sim:.2f}"
            return tier, None

    if cand.get("norm_title") and ref.get("norm_title"):
        sim = title_jaccard(cand["norm_title"], ref["norm_title"])
        if sim >= threshold:
            cy, ry = cand.get("year"), ref.get("year")
            ca, ra = cand.get("first_author_surname"), ref.get("first_author_surname")
            author_ok = not ca or not ra or ca == ra
            year_ok = cy is None or ry is None or abs(cy - ry) <= 1
            if author_ok and year_ok:
                note = "year_drift_warning" if (cy and ry and cy != ry) else None
                return "title_author_year_match", note
    return None, None


def freeze_reference_set(raw_refs: list[dict[str, Any]], anchor_ids: set[str]) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    frozen: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    seen_ids: dict[tuple[str, str], str] = {}
    seen_titles: dict[str, str] = {}
    dup_count = 0
    retracted_unavail = 0
    missing_meta_count = 0

    for idx, raw in enumerate(raw_refs, start=1):
        rec = extract_record_fields(raw, idx, "REF")
        if rec["ref_id"] in anchor_ids or rec["doi"] in anchor_ids:
            rec["is_anchor"] = True

        matched_dup: str | None = None
        for k in ("doi", "pmid", "pmcid", "arxiv_id"):
            val = rec.get(k, "")
            if val and (k, val) in seen_ids:
                matched_dup = seen_ids[(k, val)]
                break
        if not matched_dup and rec["norm_title"] and rec["norm_title"] in seen_titles:
            matched_dup = seen_titles[rec["norm_title"]]

        if matched_dup:
            dup_count += 1
            uncertainties.append({
                "issue_type": "duplicate_in_reference_set",
                "ref_id": rec["ref_id"],
                "description": f"Duplicate of {matched_dup} removed from eligible denominator while preserving raw_reference_count.",
                "manual_review_target": f"reference:{rec['ref_id']} vs {matched_dup}",
            })
            continue

        if rec["retracted"] or rec["unavailable_fulltext"]:
            retracted_unavail += 1
            uncertainties.append({
                "issue_type": "retracted_or_unavailable",
                "ref_id": rec["ref_id"],
                "description": f"Reference {rec['ref_id']} flagged retracted={rec['retracted']}, unavailable_fulltext={rec['unavailable_fulltext']}.",
                "manual_review_target": f"reference:{rec['ref_id']}",
            })

        if not (rec["doi"] or rec["pmid"] or rec["pmcid"] or rec["arxiv_id"] or rec["norm_title"]):
            missing_meta_count += 1
            uncertainties.append({
                "issue_type": "missing_metadata",
                "ref_id": rec["ref_id"],
                "description": f"Reference {rec['ref_id']} lacks both standard identifiers and title.",
                "manual_review_target": f"reference:{rec['ref_id']}",
            })

        for k in ("doi", "pmid", "pmcid", "arxiv_id"):
            if rec.get(k):
                seen_ids[(k, rec[k])] = rec["ref_id"]
        if rec["norm_title"]:
            seen_titles[rec["norm_title"]] = rec["ref_id"]
        frozen.append(rec)

    summary = {
        "raw_reference_count": len(raw_refs),
        "eligible_reference_count": len(frozen),
        "duplicate_count": dup_count,
        "retracted_or_unavailable_count": retracted_unavail,
        "missing_metadata_count": missing_meta_count,
        "anchor_seed_count": sum(1 for r in frozen if r["is_anchor"]),
    }
    return frozen, summary, uncertainties


def _discover_input_dir(explicit_dir: Path | None) -> Path:
    if explicit_dir is not None:
        return explicit_dir
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            return cand
    return Path.cwd()


def _parse_json_file(
    p: Path,
    rel: str,
    raw_refs: list[dict[str, Any]],
    query_rounds: list[dict[str, Any]],
    import_states: list[dict[str, Any]],
    graph_edges: list[dict[str, Any]],
) -> None:
    try:
        obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError:
        return
    lname = p.name.lower()
    if isinstance(obj, dict):
        if ("reference" in lname or "seed" in lname or "anchor" in lname) and isinstance(obj.get("records"), list):
            raw_refs.extend(obj["records"])
        elif isinstance(obj.get("reference_set"), list):
            raw_refs.extend(obj["reference_set"])
        if (
            "import" in lname
            or "incremental_import_state" in obj
            or "state_id" in obj
            or "imported" in obj
            or (str(obj.get("status") or "").lower() == "pending" and isinstance(obj.get("records") or obj.get("results"), list))
        ):
            import_states.append({"file": rel, **obj})
        if isinstance(obj.get("edges"), list) or "graph" in lname or "citation" in lname or "snowball" in lname:
            for e in obj.get("edges", []) if isinstance(obj.get("edges"), list) else []:
                if isinstance(e, dict):
                    graph_edges.append(e)
        if isinstance(obj.get("results"), list):
            query_rounds.append({
                "round_id": obj.get("round_id") or p.stem,
                "round_type": obj.get("round_type") or "initial_query",
                "query_string": obj.get("query_string") or obj.get("query") or "",
                "source_db": obj.get("source_db") or obj.get("source") or p.stem,
                "search_field": obj.get("search_field") or "unspecified",
                "time_window": obj.get("time_window") or "unspecified",
                "language_filter": obj.get("language_filter") or "",
                "exclude_preprints": obj.get("exclude_preprints", False),
                "excluded_candidates": obj.get("excluded_candidates") or obj.get("screened_out") or [],
                "results": obj["results"],
            })
        elif isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
            query_rounds.append({
                "round_id": p.stem,
                "round_type": "initial_query",
                "query_string": obj["message"].get("query", {}).get("search-terms", ""),
                "source_db": "crossref_local_snapshot",
                "search_field": "crossref_metadata",
                "time_window": "unspecified",
                "results": obj["message"]["items"],
            })
        elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
            query_rounds.append({
                "round_id": p.stem,
                "round_type": "initial_query",
                "query_string": obj.get("request", {}).get("queryString", ""),
                "source_db": "europepmc_local_snapshot",
                "search_field": "europepmc_metadata",
                "time_window": "unspecified",
                "results": obj["resultList"]["result"],
            })
    elif isinstance(obj, list):
        if any(k in lname for k in ("ref", "gold", "seed", "anchor")):
            raw_refs.extend([x for x in obj if isinstance(x, dict)])
        elif any(k in lname for k in ("graph", "edge", "snowball")):
            graph_edges.extend([x for x in obj if isinstance(x, dict)])
        else:
            query_rounds.append({
                "round_id": p.stem,
                "round_type": "initial_query",
                "query_string": "",
                "source_db": p.stem,
                "results": [x for x in obj if isinstance(x, dict)],
            })


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data: dict[str, Any] = {}
    case_json_status = "missing"
    if case_path.exists():
        try:
            loaded = json.loads(case_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
                case_json_status = "ok"
        except json.JSONDecodeError:
            case_json_status = "invalid_json"
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    files_inventory: list[dict[str, Any]] = []
    raw_refs: list[dict[str, Any]] = []
    query_rounds: list[dict[str, Any]] = []
    import_states: list[dict[str, Any]] = []
    graph_edges: list[dict[str, Any]] = []
    pdf_previews: list[dict[str, Any]] = []
    anchor_ids: set[str] = set()

    for key in ("anchor_ids", "seed_ids", "anchor_papers", "seed_set"):
        val = case_data.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    anchor_ids.add(item.strip())
                    anchor_ids.add(norm_doi(item))
                elif isinstance(item, dict):
                    item["is_anchor"] = True
                    raw_refs.append(item)

    for key in ("reference_set", "known_references", "gold_references", "references"):
        if isinstance(case_data.get(key), list):
            raw_refs.extend(case_data[key])
    for key in ("search_rounds", "query_rounds", "queries", "retrieval_rounds"):
        if isinstance(case_data.get(key), list):
            query_rounds.extend(case_data[key])
    for key in ("incremental_import_states", "import_states"):
        if isinstance(case_data.get(key), list):
            import_states.extend(case_data[key])
    for key in ("reference_graph", "citation_graph", "snowball_edges"):
        val = case_data.get(key)
        if isinstance(val, list):
            graph_edges.extend([e for e in val if isinstance(e, dict)])
        elif isinstance(val, dict) and isinstance(val.get("edges"), list):
            graph_edges.extend([e for e in val["edges"] if isinstance(e, dict)])

    is_cwd_fallback = input_dir.resolve() == Path.cwd().resolve()
    iterator = sorted(input_dir.iterdir()) if is_cwd_fallback else sorted(input_dir.rglob("*"))
    for p in iterator:
        if not p.is_file() or p.name.startswith("."):
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size, "ext": p.suffix.lower()})
        if rel in ("case.json", "task.md", "result.json"):
            continue
        ext = p.suffix.lower()
        lname = p.name.lower()
        if ext == ".json":
            _parse_json_file(p, rel, raw_refs, query_rounds, import_states, graph_edges)
        elif ext == ".jsonl":
            objs = []
            for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.strip():
                    try:
                        objs.append(json.loads(ln))
                    except json.JSONDecodeError:
                        pass
            if any(k in lname for k in ("ref", "gold", "seed")):
                raw_refs.extend([x for x in objs if isinstance(x, dict)])
            elif objs:
                query_rounds.append({"round_id": p.stem, "round_type": "initial_query", "source_db": p.stem, "results": objs})
        elif ext in (".csv", ".tsv"):
            rows = load_tabular_records(p)
            if any(k in lname for k in ("ref", "gold", "seed", "anchor")):
                raw_refs.extend(rows)
            elif "graph" in lname or "edge" in lname or "citation" in lname:
                graph_edges.extend(rows)
            else:
                query_rounds.append({"round_id": p.stem, "round_type": "initial_query", "query_string": "", "source_db": p.stem, "results": rows})
        elif ext == ".bib":
            recs = load_bib_records(p)
            if any(k in lname for k in ("ref", "gold", "seed")):
                raw_refs.extend(recs)
            else:
                query_rounds.append({"round_id": p.stem, "round_type": "initial_query", "source_db": p.stem, "results": recs})
        elif ext == ".ris":
            recs = load_ris_records(p)
            if any(k in lname for k in ("ref", "gold", "seed")):
                raw_refs.extend(recs)
            else:
                query_rounds.append({"round_id": p.stem, "round_type": "initial_query", "source_db": p.stem, "results": recs})
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_snippet(p))

    return {
        "case_id": str(case_data.get("case_id", "")),
        "case_json_status": case_json_status,
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory,
        "raw_refs": raw_refs,
        "anchor_ids": anchor_ids,
        "query_rounds": query_rounds,
        "import_states": import_states,
        "graph_edges": graph_edges,
        "pdf_previews": pdf_previews,
        "case_data": case_data,
    }


def _parse_time_window(tw: str) -> tuple[int | None, int | None]:
    years = [int(y) for y in YEAR_RE.findall(tw or "")]
    if len(years) >= 2:
        return min(years), max(years)
    if len(years) == 1:
        return years[0], years[0]
    return None, None


def _extract_query_terms(query_str: str) -> set[str]:
    cleaned = re.sub(r"\b(AND|OR|NOT|TITLE|ABS|TIAB|MESH|ALL|YEAR|PUB)\b", " ", query_str or "", flags=re.I)
    toks = [t for t in norm_title(cleaned).split() if len(t) > 2 and t not in STOPWORDS]
    return set(toks)


def _compute_snowballing(
    frozen_refs: list[dict[str, Any]],
    keyword_covered_ids: set[str],
    graph_edges: list[dict[str, Any]],
) -> dict[str, Any]:
    ref_ids = {r["ref_id"] for r in frozen_refs}
    doi_to_id = {r["doi"]: r["ref_id"] for r in frozen_refs if r["doi"]}

    def resolve_node(token: str) -> str:
        t = token.strip()
        if t in ref_ids:
            return t
        nd = norm_doi(t)
        return doi_to_id.get(nd, t)

    adj_backward: dict[str, set[str]] = {}  # paper -> set of papers it cites
    adj_forward: dict[str, set[str]] = {}   # paper -> set of papers citing it
    edge_count = 0

    for r in frozen_refs:
        rid = r["ref_id"]
        for target in r.get("backward_refs", []):
            tgt = resolve_node(target)
            adj_backward.setdefault(rid, set()).add(tgt)
            adj_forward.setdefault(tgt, set()).add(rid)
            edge_count += 1
        for src in r.get("forward_cites", []):
            s = resolve_node(src)
            adj_forward.setdefault(rid, set()).add(s)
            adj_backward.setdefault(s, set()).add(rid)
            edge_count += 1

    for e in graph_edges:
        src = resolve_node(str(e.get("source") or e.get("from") or e.get("citing") or ""))
        tgt = resolve_node(str(e.get("target") or e.get("to") or e.get("cited") or ""))
        rel_type = str(e.get("type") or e.get("direction") or "cites").lower()
        if not src or not tgt:
            continue
        if rel_type in {"cited_by", "forward"}:
            adj_forward.setdefault(src, set()).add(tgt)
            adj_backward.setdefault(tgt, set()).add(src)
        else:
            adj_backward.setdefault(src, set()).add(tgt)
            adj_forward.setdefault(tgt, set()).add(src)
        edge_count += 1

    kw_omitted = ref_ids - keyword_covered_ids
    backward_hits: set[str] = set()
    forward_hits: set[str] = set()
    for seed in keyword_covered_ids:
        backward_hits |= (adj_backward.get(seed, set()) & kw_omitted)
        forward_hits |= (adj_forward.get(seed, set()) & kw_omitted)

    union_hits = backward_hits | forward_hits
    elig = len(ref_ids)
    kw_n = len(keyword_covered_ids)
    comb_n = kw_n + len(union_hits)
    return {
        "graph_edges_count": edge_count,
        "keyword_covered_count": kw_n,
        "keyword_recall_rate": round(kw_n / elig, 6) if elig else 0.0,
        "backward_snowball_recoverable_count": len(backward_hits),
        "backward_snowball_ids": sorted(backward_hits),
        "forward_snowball_recoverable_count": len(forward_hits),
        "forward_snowball_ids": sorted(forward_hits),
        "snowball_union_recoverable_count": len(union_hits),
        "snowball_union_ids": sorted(union_hits),
        "combined_keyword_plus_snowball_count": comb_n,
        "combined_keyword_plus_snowball_recall": round(comb_n / elig, 6) if elig else 0.0,
        "keyword_blindspot_rescue_rate": round(len(union_hits) / len(kw_omitted), 6) if kw_omitted else 0.0,
        "unreached_by_keyword_and_snowball_ids": sorted(kw_omitted - union_hits),
    }


def _compute_pico_matrix(
    case_data: dict[str, Any],
    frozen_refs: list[dict[str, Any]],
    covered_by: dict[str, dict[str, Any]],
    query_rounds: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    pico_spec = case_data.get("pico") or case_data.get("concepts") or {}
    facets_map: dict[str, list[str]] = {}
    if isinstance(pico_spec, dict):
        for k, v in pico_spec.items():
            terms = _as_list(v) if not isinstance(v, str) else [t.strip() for t in re.split(r"[,;/]| OR ", v) if t.strip()]
            if terms:
                facets_map[str(k)] = [t.lower() for t in terms]
    elif isinstance(pico_spec, list):
        for idx, item in enumerate(pico_spec, 1):
            if isinstance(item, dict):
                name = str(item.get("facet") or item.get("name") or f"concept_{idx}")
                terms = _as_list(item.get("terms") or item.get("synonyms") or item.get("keywords"))
                if terms:
                    facets_map[name] = [t.lower() for t in terms]

    # Auto-infer PICO/concept tags from references if none specified
    if not facets_map:
        for r in frozen_refs:
            for f in r.get("facets", []):
                key = f.split(":", 1)[0].strip()
                val = f.split(":", 1)[1].strip().lower() if ":" in f else f.lower()
                facets_map.setdefault(key, [])
                if val and val not in facets_map[key]:
                    facets_map[key].append(val)

    all_q_text = " ".join(str(rnd.get("query_string") or "").lower() for rnd in query_rounds)
    matrix: list[dict[str, Any]] = []
    for fname, terms in facets_map.items():
        matching_refs: list[str] = []
        covered_refs: list[str] = []
        omitted_refs: list[str] = []
        missing_terms: set[str] = set()
        for r in frozen_refs:
            blob = " ".join([r["title"], r["abstract"], " ".join(r["keywords"]), " ".join(r["facets"])]).lower()
            if any(t in blob for t in terms) or any(fname.lower() in f.lower() for f in r["facets"]):
                matching_refs.append(r["ref_id"])
                if r["ref_id"] in covered_by:
                    covered_refs.append(r["ref_id"])
                else:
                    omitted_refs.append(r["ref_id"])
        for t in terms:
            if t not in all_q_text:
                missing_terms.add(t)
        total = len(matching_refs)
        matrix.append({
            "facet": fname,
            "concept_terms": terms,
            "expected_ref_count": total,
            "covered_ref_count": len(covered_refs),
            "omitted_ref_ids": omitted_refs,
            "facet_recall_rate": round(len(covered_refs) / total, 6) if total else None,
            "missing_terms_in_queries": sorted(missing_terms),
            "has_query_gap": bool(omitted_refs and missing_terms),
        })
    return matrix


def _classify_omitted_ref(
    ref: dict[str, Any],
    search_rounds: list[dict[str, Any]],
    pending_imports: set[str],
    screened_out_map: dict[str, str],
) -> dict[str, Any]:
    rid = ref["ref_id"]
    if ref["retracted"] or ref["unavailable_fulltext"]:
        return {
            "miss_category": "retracted_or_unavailable",
            "leakage_axis": "access_or_retraction",
            "attributed_query_id": search_rounds[0]["round_id"] if search_rounds else "NONE",
            "attributed_field": "record_status",
            "attributed_source": ref["source"] or "frozen_reference_set",
            "root_cause_evidence": f"Reference {rid} is flagged retracted={ref['retracted']}, unavailable_fulltext={ref['unavailable_fulltext']}.",
        }
    if rid in screened_out_map:
        return {
            "miss_category": "screening_false_exclusion",
            "leakage_axis": "screening_filter",
            "attributed_query_id": screened_out_map[rid],
            "attributed_field": "screening_decision",
            "attributed_source": "local_screening_log",
            "root_cause_evidence": f"Reference {rid} was retrieved in {screened_out_map[rid]} but removed in excluded_candidates.",
        }
    if rid in pending_imports:
        return {
            "miss_category": "incremental_import_pending",
            "leakage_axis": "incremental_import",
            "attributed_query_id": "PENDING_IMPORT",
            "attributed_field": "import_batch",
            "attributed_source": "organizer_local_import",
            "root_cause_evidence": f"Reference {rid} resides in an unimported/pending incremental_import_state shard.",
        }
    if not (ref["doi"] or ref["pmid"] or ref["pmcid"] or ref["arxiv_id"] or ref["norm_title"]):
        return {
            "miss_category": "identifier_anomaly_or_conflict",
            "leakage_axis": "identifier_anomaly",
            "attributed_query_id": search_rounds[0]["round_id"] if search_rounds else "NONE",
            "attributed_field": "identifiers",
            "attributed_source": ref["source"] or "frozen_reference_set",
            "root_cause_evidence": f"Reference {rid} lacks standard identifiers (DOI/PMID/PMCID/arXiv) and title.",
        }

    # Check explicit query round constraints
    ref_yr = ref.get("epub_year") or ref.get("year")
    queried_dbs = {str(r.get("source_db") or "").lower() for r in search_rounds if r.get("source_db")}

    # Language filter leakage
    lang_rounds = [r for r in search_rounds if r.get("language_filter")]
    if lang_rounds and ref["language"] not in {"en", "english", ""}:
        r0 = lang_rounds[0]
        lf = str(r0.get("language_filter", ""))
        if ref["language"] not in lf.lower():
            return {
                "miss_category": "query_synonym_miss",
                "leakage_axis": "language_filter",
                "attributed_query_id": str(r0.get("round_id") or "Q1"),
                "attributed_field": "language_filter",
                "attributed_source": str(r0.get("source_db") or "unknown"),
                "root_cause_evidence": f"Query {r0.get('round_id')} restricted language_filter={lf!r}, excluding {rid} (language={ref['language']!r}).",
            }

    # Preprint filter leakage
    preprint_rounds = [r for r in search_rounds if _bool_flag(r.get("exclude_preprints"))]
    if preprint_rounds and ref["is_preprint"]:
        r0 = preprint_rounds[0]
        return {
            "miss_category": "source_db_not_indexed",
            "leakage_axis": "preprint_filter",
            "attributed_query_id": str(r0.get("round_id") or "Q1"),
            "attributed_field": "publication_type",
            "attributed_source": str(r0.get("source_db") or "unknown"),
            "root_cause_evidence": f"Query {r0.get('round_id')} applied exclude_preprints=True, filtering out preprint {rid} (venue={ref['venue']!r}, arxiv_id={ref['arxiv_id']!r}).",
        }

    # Time window truncation
    tw_rounds = [(r, *_parse_time_window(str(r.get("time_window") or ""))) for r in search_rounds]
    bounded_tw = [(r, lo, hi) for r, lo, hi in tw_rounds if lo is not None and hi is not None]
    if bounded_tw and ref_yr is not None:
        if all(ref_yr < lo or ref_yr > hi for _, lo, hi in bounded_tw):
            r0, lo, hi = bounded_tw[0]
            return {
                "miss_category": "time_window_truncation",
                "leakage_axis": "time_window",
                "attributed_query_id": str(r0.get("round_id") or "Q1"),
                "attributed_field": "publication_year",
                "attributed_source": str(r0.get("source_db") or "unknown"),
                "root_cause_evidence": f"All bounded query windows (e.g., {r0.get('round_id')} {lo}-{hi}) excluded {rid} (year={ref_yr}).",
            }

    # Source DB not indexed
    if ref["indexed_in"] and queried_dbs and all(db not in queried_dbs for db in ref["indexed_in"]):
        r0 = search_rounds[0] if search_rounds else {}
        return {
            "miss_category": "source_db_not_indexed",
            "leakage_axis": "database_coverage",
            "attributed_query_id": str(r0.get("round_id") or "Q1"),
            "attributed_field": "source_db",
            "attributed_source": ",".join(sorted(queried_dbs)),
            "root_cause_evidence": f"Reference {rid} is indexed in {ref['indexed_in']}, none of which matches queried DBs {sorted(queried_dbs)}.",
        }

    # Field restriction too narrow (query terms present in abstract/keywords but query searched title only)
    title_only_rounds = [r for r in search_rounds if "title" in str(r.get("search_field") or "").lower() and "abstract" not in str(r.get("search_field") or "").lower()]
    if title_only_rounds:
        r0 = title_only_rounds[0]
        q_terms = _extract_query_terms(str(r0.get("query_string") or ""))
        abs_kw = norm_title(ref["abstract"] + " " + " ".join(ref["keywords"]))
        ttl = ref["norm_title"]
        matched_in_abs = sorted(t for t in q_terms if t in abs_kw and t not in ttl)
        if matched_in_abs or (ref["abstract"] and q_terms and not (q_terms & set(ttl.split()))):
            return {
                "miss_category": "field_restriction_too_narrow",
                "leakage_axis": "search_field",
                "attributed_query_id": str(r0.get("round_id") or "Q1"),
                "attributed_field": str(r0.get("search_field") or "title_only"),
                "attributed_source": str(r0.get("source_db") or "unknown"),
                "root_cause_evidence": f"Query {r0.get('round_id')} restricted search_field={r0.get('search_field')!r}; terms {matched_in_abs or sorted(q_terms)[:3]} occur outside title in abstract/keywords.",
            }

    # Query synonym miss
    if search_rounds:
        r0 = search_rounds[0]
        q_terms = _extract_query_terms(str(r0.get("query_string") or ""))
        ref_terms = [t for t in (ref["norm_title"] + " " + norm_title(" ".join(ref["keywords"]))).split() if len(t) > 3 and t not in STOPWORDS]
        unmatched_ref_terms = [t for t in ref_terms if t not in q_terms][:5]
        return {
            "miss_category": "query_synonym_miss",
            "leakage_axis": "vocabulary_synonym",
            "attributed_query_id": str(r0.get("round_id") or "Q1"),
            "attributed_field": str(r0.get("search_field") or "title_abstract"),
            "attributed_source": str(r0.get("source_db") or "unknown"),
            "root_cause_evidence": f"Query {r0.get('round_id')} ({r0.get('query_string')!r}) lacks reference vocabulary tokens {unmatched_ref_terms}.",
        }

    return {
        "miss_category": "other",
        "leakage_axis": "unspecified",
        "attributed_query_id": "NONE",
        "attributed_field": "unspecified",
        "attributed_source": ref["source"] or "local_corpus",
        "root_cause_evidence": f"No search round matched reference {rid} in local snapshot.",
    }


def _build_refined_queries(omitted_items: list[dict[str, Any]], frozen_by_id: dict[str, dict[str, Any]], search_rounds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_axis: dict[str, list[dict[str, Any]]] = {}
    for o in omitted_items:
        by_axis.setdefault(o.get("leakage_axis", "other"), []).append(o)

    base_q = str(search_rounds[0].get("query_string") or "") if search_rounds else ""
    proposals: list[dict[str, Any]] = []

    if "vocabulary_synonym" in by_axis or "search_field" in by_axis:
        targets = by_axis.get("vocabulary_synonym", []) + by_axis.get("search_field", [])
        syn_tokens: list[str] = []
        for t in targets:
            ref = frozen_by_id.get(t["ref_id"], {})
            toks = [w for w in norm_title(ref.get("title", "")).split() if len(w) > 4 and w not in STOPWORDS]
            for w in toks[:3]:
                if w not in syn_tokens and w not in base_q.lower():
                    syn_tokens.append(w)
        syn_clause = " OR ".join(f'"{w}"' for w in syn_tokens[:6]) or '"variant_term"'
        proposals.append({
            "proposal_id": "PROP-VOCAB-FIELD",
            "target_omitted_ref_ids": [t["ref_id"] for t in targets],
            "proposed_query": f"({base_q or 'CORE_CONCEPT'}) AND ({syn_clause})[Title/Abstract]",
            "search_field": "title_abstract_keywords",
            "expected_new_hits": len(targets),
            "precision_guard_strategy": "Keep core PICO AND-intersection intact and restrict expanded synonyms to Title/Abstract (not unfielded fulltext) to prevent precision collapse.",
            "estimated_noise_risk": "low",
        })

    if "time_window" in by_axis:
        targets = by_axis["time_window"]
        yrs = [frozen_by_id[t["ref_id"]]["year"] for t in targets if frozen_by_id.get(t["ref_id"], {}).get("year")]
        lo = min(yrs) if yrs else "earliest"
        proposals.append({
            "proposal_id": "PROP-TIME-WINDOW",
            "target_omitted_ref_ids": [t["ref_id"] for t in targets],
            "proposed_query": f"({base_q or 'CORE_CONCEPT'})[Title/Abstract] AND pub_year:[{lo} TO *]",
            "search_field": "publication_year",
            "expected_new_hits": len(targets),
            "precision_guard_strategy": "Extend date boundary only for the exact truncated landmark years while keeping original PICO terms unchanged.",
            "estimated_noise_risk": "low",
        })

    if "preprint_filter" in by_axis or "database_coverage" in by_axis:
        targets = by_axis.get("preprint_filter", []) + by_axis.get("database_coverage", [])
        dbs = sorted({db for t in targets for db in frozen_by_id.get(t["ref_id"], {}).get("indexed_in", [])})
        proposals.append({
            "proposal_id": "PROP-DB-PREPRINT",
            "target_omitted_ref_ids": [t["ref_id"] for t in targets],
            "proposed_query": f"({base_q or 'CORE_CONCEPT'})[Title/Abstract] (include preprints / target DBs: {', '.join(dbs) or 'EuropePMC+arXiv'})",
            "search_field": "source_db_and_pub_type",
            "expected_new_hits": len(targets),
            "precision_guard_strategy": "Restrict preprint/extra-DB sweep to exact Title/Abstract core PICO terms + 1-hop citation snowballing from anchor hits.",
            "estimated_noise_risk": "medium",
        })

    if "language_filter" in by_axis:
        targets = by_axis["language_filter"]
        langs = sorted({frozen_by_id.get(t["ref_id"], {}).get("language", "non-en") for t in targets})
        proposals.append({
            "proposal_id": "PROP-LANGUAGE",
            "target_omitted_ref_ids": [t["ref_id"] for t in targets],
            "proposed_query": f"({base_q or 'CORE_CONCEPT'})[Title/Abstract] with language_filter=ALL ({', '.join(langs)})",
            "search_field": "language_filter",
            "expected_new_hits": len(targets),
            "precision_guard_strategy": "Lift English-only filter only with translated core PICO terms or English-title metadata matching.",
            "estimated_noise_risk": "low",
        })

    return proposals


def analyze(input_dir: Path, title_threshold: float = 0.85) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    frozen_refs, ref_summary, ref_uncertainties = freeze_reference_set(inv["raw_refs"], inv["anchor_ids"])
    frozen_by_id = {r["ref_id"]: r for r in frozen_refs}
    uncertainties: list[dict[str, Any]] = list(ref_uncertainties)

    for pdfp in inv["pdf_previews"]:
        if pdfp.get("needs_ocr"):
            uncertainties.append({
                "issue_type": "scanned_pdf_needs_ocr",
                "description": f"PDF {pdfp['filename']} yielded <30 chars of text; OCR required before claiming full coverage.",
                "manual_review_target": f"file:{pdfp['filename']}",
            })

    covered_by: dict[str, dict[str, Any]] = {}
    keyword_covered_ids: set[str] = set()
    round_progression: list[dict[str, Any]] = []
    db_hits: dict[str, set[str]] = {}
    db_raw_total: dict[str, int] = {}
    db_rounds: dict[str, list[str]] = {}
    import_only_hits: set[str] = set()
    pending_imports: set[str] = set()
    screened_out_map: dict[str, str] = {}

    all_rounds = list(inv["query_rounds"])
    for ist in inv["import_states"]:
        recs = ist.get("records") or ist.get("results") or []
        if str(ist.get("status") or "").lower() == "pending" or ist.get("imported") is False:
            for c_idx, raw_c in enumerate(recs, start=1):
                if isinstance(raw_c, dict):
                    cand = extract_record_fields(raw_c, c_idx, "PEND")
                    for ref in frozen_refs:
                        tier, _ = match_candidate(cand, ref, threshold=title_threshold)
                        if tier:
                            pending_imports.add(ref["ref_id"])
            uncertainties.append({
                "issue_type": "incremental_import_pending",
                "description": f"Incremental import batch {ist.get('state_id') or ist.get('file')} is marked pending/unimported.",
                "manual_review_target": f"import:{ist.get('state_id') or ist.get('file')}",
            })
            continue
        if isinstance(recs, list):
            all_rounds.append({
                "round_id": str(ist.get("state_id") or ist.get("file") or "import_state"),
                "round_type": "incremental_import",
                "query_string": "[LOCAL_INCREMENTAL_IMPORT]",
                "source_db": str(ist.get("source_db") or "organizer_local_import"),
                "results": recs,
            })

    elig = ref_summary["eligible_reference_count"]

    for r_idx, rnd in enumerate(all_rounds, start=1):
        rid = str(rnd.get("round_id") or f"R{r_idx}")
        rtype = str(rnd.get("round_type") or ("initial_query" if r_idx == 1 else "supplemental_query"))
        if rtype not in ("initial_query", "supplemental_query", "incremental_import"):
            rtype = "supplemental_query"
        sdb = str(rnd.get("source_db") or "unknown")
        results = rnd.get("results") or []

        for exc_idx, raw_exc in enumerate(rnd.get("excluded_candidates") or [], start=1):
            if isinstance(raw_exc, dict):
                ec = extract_record_fields(raw_exc, exc_idx, f"{rid}-EXC")
                for ref in frozen_refs:
                    tier, _ = match_candidate(ec, ref, threshold=title_threshold)
                    if tier:
                        screened_out_map[ref["ref_id"]] = rid

        new_hits = 0
        dup_hits = 0
        total_ref_matches_in_round = 0
        for c_idx, raw_c in enumerate(results, start=1):
            if not isinstance(raw_c, dict):
                continue
            cand = extract_record_fields(raw_c, c_idx, f"{rid}-HIT")
            for ref in frozen_refs:
                tier, note = match_candidate(cand, ref, threshold=title_threshold)
                if note and note.startswith("identifier_conflict"):
                    uncertainties.append({
                        "issue_type": "identifier_anomaly_or_conflict",
                        "ref_id": ref["ref_id"],
                        "description": f"Match conflict in {rid} against {ref['ref_id']}: {note}",
                        "manual_review_target": f"round:{rid} vs reference:{ref['ref_id']}",
                    })
                    continue
                if tier:
                    total_ref_matches_in_round += 1
                    if rtype != "incremental_import":
                        keyword_covered_ids.add(ref["ref_id"])
                        db_hits.setdefault(sdb, set()).add(ref["ref_id"])
                    if ref["ref_id"] not in covered_by:
                        covered_by[ref["ref_id"]] = {
                            "first_round_id": rid,
                            "round_type": rtype,
                            "match_tier": tier,
                            "note": note,
                            "candidate_id": cand["ref_id"],
                        }
                        new_hits += 1
                        if rtype == "incremental_import":
                            import_only_hits.add(ref["ref_id"])
                    else:
                        dup_hits += 1
                    break

        if rtype != "incremental_import":
            db_raw_total[sdb] = db_raw_total.get(sdb, 0) + len(results)
            db_rounds.setdefault(sdb, []).append(rid)

        is_spin = (rtype == "supplemental_query" and new_hits == 0)
        if is_spin:
            uncertainties.append({
                "issue_type": "empty_spin_round",
                "description": f"Supplemental round {rid} yielded 0 new unique reference hits (duplicate_hits={dup_hits}); omission did NOT decrease.",
                "manual_review_target": f"round:{rid}",
            })

        round_progression.append({
            "round_id": rid,
            "round_type": rtype,
            "query_string": str(rnd.get("query_string") or ""),
            "source_db": sdb,
            "search_field": str(rnd.get("search_field") or ""),
            "time_window": str(rnd.get("time_window") or ""),
            "raw_result_count": len(results),
            "new_unique_hits": new_hits,
            "duplicate_hits": dup_hits,
            "cumulative_covered": len(covered_by),
            "marginal_recall_gain": round(new_hits / elig, 6) if elig else 0.0,
            "precision_proxy": round(total_ref_matches_in_round / len(results), 6) if results else 0.0,
            "is_empty_spin": is_spin,
            "reported_omission_decreased": new_hits > 0,
        })

    # Order-independent per-database unique contribution & marginal recall
    database_contribution_matrix: list[dict[str, Any]] = []
    for sdb in sorted(db_rounds):
        hits = db_hits.get(sdb, set())
        others_union: set[str] = set()
        for other_db, ohits in db_hits.items():
            if other_db != sdb:
                others_union |= ohits
        unique_ids = sorted(hits - others_union)
        raw_tot = db_raw_total.get(sdb, 0)
        database_contribution_matrix.append({
            "source_db": sdb,
            "rounds": db_rounds[sdb],
            "total_raw_results": raw_tot,
            "covered_count": len(hits),
            "db_recall_rate": round(len(hits) / elig, 6) if elig else 0.0,
            "unique_covered_count": len(unique_ids),
            "unique_ref_ids": unique_ids,
            "unique_marginal_recall": round(len(unique_ids) / elig, 6) if elig else 0.0,
            "overlap_with_other_dbs_count": len(hits) - len(unique_ids),
            "leave_one_out_recall_drop": round(len(unique_ids) / elig, 6) if elig else 0.0,
            "precision_proxy": round(len(hits) / raw_tot, 6) if raw_tot else 0.0,
        })

    # Anchor / seed-set recall
    anchors = [r for r in frozen_refs if r["is_anchor"]]
    anchor_cov = [r["ref_id"] for r in anchors if r["ref_id"] in covered_by]
    anchor_omit = [r["ref_id"] for r in anchors if r["ref_id"] not in covered_by]
    anchor_seed_recall = {
        "anchor_total": len(anchors),
        "anchor_covered": len(anchor_cov),
        "anchor_omitted": len(anchor_omit),
        "anchor_recall_rate": round(len(anchor_cov) / len(anchors), 6) if anchors else None,
        "covered_anchor_ids": anchor_cov,
        "omitted_anchor_ids": anchor_omit,
    }

    # Snowballing vs keyword blindspots
    snowballing_analysis = _compute_snowballing(frozen_refs, keyword_covered_ids, inv["graph_edges"])

    # PICO / concept coverage matrix
    search_rounds_only = [r for r in all_rounds if r.get("round_type") != "incremental_import"]
    pico_matrix = _compute_pico_matrix(inv["case_data"], frozen_refs, covered_by, search_rounds_only)

    cov_n = len(covered_by)
    omit_n = elig - cov_n
    cov_rate = round(cov_n / elig, 6) if elig > 0 else 0.0
    omit_rate = round(omit_n / elig, 6) if elig > 0 else 0.0

    item_matrix: list[dict[str, Any]] = []
    omitted_items: list[dict[str, Any]] = []
    leakage_counts: dict[str, int] = {}

    for ref in frozen_refs:
        hit = covered_by.get(ref["ref_id"])
        if hit:
            item_matrix.append({
                "ref_id": ref["ref_id"],
                "title": ref["title"],
                "doi": ref["doi"],
                "year": ref["year"],
                "is_anchor": ref["is_anchor"],
                "status": "covered",
                "first_round_id": hit["first_round_id"],
                "match_tier": hit["match_tier"],
            })
        else:
            item_matrix.append({
                "ref_id": ref["ref_id"],
                "title": ref["title"],
                "doi": ref["doi"],
                "year": ref["year"],
                "is_anchor": ref["is_anchor"],
                "status": "omitted",
                "first_round_id": None,
                "match_tier": "unmatched",
            })
            attr = _classify_omitted_ref(ref, search_rounds_only, pending_imports, screened_out_map)
            axis = attr["leakage_axis"]
            leakage_counts[axis] = leakage_counts.get(axis, 0) + 1
            omitted_items.append({
                "ref_id": ref["ref_id"],
                "title": ref["title"],
                "year": ref["year"],
                "is_anchor": ref["is_anchor"],
                "preliminary_category": attr["miss_category"],
                **attr,
            })

    refined_queries = _build_refined_queries(omitted_items, frozen_by_id, search_rounds_only)

    # Determine honest clean vs partial status (never over-mark clean solvable cases!)
    has_blocking_anomalies = (
        elig == 0
        or ref_summary["retracted_or_unavailable_count"] > 0
        or ref_summary["missing_metadata_count"] > 0
        or any(u.get("issue_type") in {"identifier_anomaly_or_conflict", "empty_spin_round", "scanned_pdf_needs_ocr", "incremental_import_pending"} for u in uncertainties)
        or inv["case_json_status"] == "invalid_json"
    )
    status = "partial" if has_blocking_anomalies else "success"

    return {
        "case_id": inv["case_id"],
        "case_json_status": inv["case_json_status"],
        "status": status,
        "output_contract": inv["output_contract"],
        "local_boundary": {
            "mode": "local_source_bound",
            "live_remote_coverage": "not_checked_offline",
            "files_count": len(inv["files_inventory"]),
        },
        "files_inventory": inv["files_inventory"],
        "pdf_previews": inv["pdf_previews"],
        "reference_set_summary": ref_summary,
        "coverage_metrics": {
            "covered_count": cov_n,
            "omitted_count": omit_n,
            "eligible_reference_count": elig,
            "coverage_rate": cov_rate,
            "omission_rate": omit_rate,
            "query_strategy_covered_count": len(keyword_covered_ids),
            "incremental_import_only_count": len(import_only_hits),
        },
        "anchor_seed_recall": anchor_seed_recall,
        "pico_concept_coverage_matrix": pico_matrix,
        "database_contribution_matrix": database_contribution_matrix,
        "snowballing_analysis": snowballing_analysis,
        "leakage_attribution": leakage_counts,
        "refined_query_proposals": refined_queries,
        "round_progression": round_progression,
        "frozen_references": [{k: v for k, v in r.items() if k != "raw"} for r in frozen_refs],
        "item_status_matrix": item_matrix,
        "omitted_candidates": omitted_items,
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    m = report["coverage_metrics"]
    rs = report["reference_set_summary"]
    anc = report["anchor_seed_recall"]
    sb = report["snowballing_analysis"]
    lines = [
        f"# Coverage & Omission Analysis (`{report['case_id']}`)",
        "",
        f"- Status: **{report['status']}** | Raw refs: **{rs['raw_reference_count']}** | Eligible denominator: **{rs['eligible_reference_count']}** | Duplicates removed: **{rs['duplicate_count']}**",
        f"- Covered: **{m['covered_count']}** ({m['coverage_rate']*100:.2f}%) | Omitted: **{m['omitted_count']}** ({m['omission_rate']*100:.2f}%)",
        f"- Anchor/seed recall: **{anc['anchor_covered']}/{anc['anchor_total']}** | Snowball recoverable from keyword hits: **+{sb['snowball_union_recoverable_count']}** (backward={sb['backward_snowball_recoverable_count']}, forward={sb['forward_snowball_recoverable_count']})",
        f"- Boundary: `{report['local_boundary']['mode']}` (`live_remote_coverage={report['local_boundary']['live_remote_coverage']}`)",
        "",
        "## Per-Database Unique Contribution",
        "| Source DB | Covered | Recall | Unique Hits | Unique Marginal Recall | Precision Proxy |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for db in report["database_contribution_matrix"]:
        lines.append(
            f"| {db['source_db']} | {db['covered_count']} | {db['db_recall_rate']*100:.1f}% | {db['unique_covered_count']} | {db['unique_marginal_recall']*100:.1f}% | {db['precision_proxy']*100:.1f}% |"
        )
    lines.extend([
        "",
        "## Round Progression",
        "| Round ID | Type | Source | New Unique Hits | Duplicate Hits | Marginal Recall Gain | Empty Spin? |",
        "| --- | --- | --- | ---: | ---: | ---: | --- |",
    ])
    for r in report["round_progression"]:
        lines.append(
            f"| {r['round_id']} | {r['round_type']} | {r['source_db']} | {r['new_unique_hits']} | {r['duplicate_hits']} | {r['marginal_recall_gain']*100:.1f}% | {r['is_empty_spin']} |"
        )
    lines.extend(["", "## Omitted Reference Items"])
    if not report["omitted_candidates"]:
        lines.append("- None")
    else:
        for o in report["omitted_candidates"]:
            lines.append(f"- `{o['ref_id']}` ({o['year']}): {o['title']} [{o['miss_category']} / {o['leakage_axis']}] — {o['root_cause_evidence']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze search coverage and omissions from local sources.")
    parser.add_argument("--input-dir", type=Path, default=None, help="Directory containing case.json, task.md, and source files")
    parser.add_argument("--out", type=Path, default=None, help="Output JSON path")
    parser.add_argument("--md-out", default="", help="Optional Markdown summary output path")
    parser.add_argument("--title-threshold", type=float, default=0.85, help="Title Jaccard similarity threshold")
    args = parser.parse_args()

    in_dir = _discover_input_dir(args.input_dir)
    out_path = args.out or (Path("/app/work/coverage_analysis.json") if Path("/app").exists() else Path("./work/coverage_analysis.json"))
    res = analyze(in_dir, title_threshold=args.title_threshold)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "coverage_metrics": res["coverage_metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
