#!/usr/bin/env python3
"""Zero-dependency (Python 3.9+ stdlib) search coverage & omission analyzer (challenge-0467f5db)."""

from __future__ import annotations

import argparse, csv, importlib, json, re, shutil, subprocess
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s\u4e00-\u9fff]+")
WS_RE = re.compile(r"\s+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
NOT_CLAUSE_RE = re.compile(r"\bNOT\s+(?:\(([^)]+)\)|\"([^\"]+)\"|([A-Za-z0-9_-]{3,}))", re.I)
PREPRINT_VENUES = ("arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "research square", "preprint")
STOPWORDS = {"a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "into", "is", "it", "of", "on", "or", "that", "the", "this", "to", "using", "via", "with", "study", "analysis", "effect", "effects", "based", "toward"}
TOP_LEVEL_KEYS = ("case_id", "status", "status_reason", "result", "evidence", "uncertainties")

norm_cmp = lambda text: WS_RE.sub(" ", (text or "")).strip().lower()
norm_doi = lambda val: DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip() if val else ""
norm_id = lambda val: re.sub(r"\s+", "", str(val)).upper().strip() if val is not None else ""
norm_title = lambda val: WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", str(val).lower())).strip() if val else ""
_bool_flag = lambda val: val if isinstance(val, bool) else str(val or "").strip().lower() in {"1", "true", "yes", "y"}
_as_list = lambda val: [] if not val else ([str(x).strip() for x in val if str(x).strip()] if isinstance(val, list) else [x.strip() for x in re.split(r"[;,|]", str(val)) if x.strip()])


def _try_json(s: str) -> Any:
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return None


def parse_first_author(authors: Any) -> tuple[str, str]:
    """Return normalized (surname, given) pair to guard against homonym collisions."""
    if not authors:
        return "", ""
    if isinstance(authors, list):
        first = authors[0]
        if isinstance(first, dict):
            fam = norm_title(first.get("family") or first.get("last") or "")
            giv = norm_title(first.get("given") or first.get("first") or "")
            if fam:
                return fam, giv.split()[0] if giv else ""
            name = str(first.get("name") or "")
        else:
            name = str(first)
    else:
        name = str(authors).split(";")[0].split(" and ")[0]
    name = name.strip()
    if "," in name:
        fam_raw, giv_raw = name.split(",", 1)
        toks = norm_title(giv_raw).split()
        return norm_title(fam_raw), toks[0] if toks else ""
    parts = norm_title(name).split()
    return (parts[-1], parts[0]) if len(parts) >= 2 else ((parts[0], "") if parts else ("", ""))


def authors_compatible(a1: tuple[str, str], a2: tuple[str, str]) -> bool:
    s1, g1, s2, g2 = *a1, *a2
    if not s1 or not s2:
        return True
    if s1 != s2:
        return False
    return not (g1 and g2 and (g1[0] != g2[0] or (len(g1) > 1 and len(g2) > 1 and g1 != g2)))


def ids_conflict(r1: dict[str, Any], r2: dict[str, Any]) -> bool:
    return any(r1.get(k) and r2.get(k) and r1[k] != r2[k] for k in ("doi", "pmid", "pmcid", "arxiv_id"))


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
    s1, s2 = set(norm_title(t1).split()), set(norm_title(t2).split())
    return len(s1 & s2) / len(s1 | s2) if s1 and s2 else 0.0


def _dir_has_real_files(cand: Path) -> bool:
    try:
        return cand.exists() and cand.is_dir() and any(not p.name.startswith(".") for p in cand.iterdir())
    except OSError:
        return False


def discover_input_dir(explicit_dir: Path | None = None, case_json: Path | None = None) -> Path:
    if explicit_dir is not None:
        return explicit_dir
    if case_json is not None:
        return case_json.parent
    cwd = Path.cwd()
    for cand in (Path("/input"), Path("/app/input"), cwd / "input", cwd / "materials"):
        if _dir_has_real_files(cand):
            return cand
    return cwd


def discover_case_json(explicit_case: Path | None = None, input_dir: Path | None = None) -> Path | None:
    if explicit_case is not None:
        return explicit_case if explicit_case.exists() else None
    cwd = Path.cwd()
    for d in (input_dir, Path("/input"), Path("/app/input"), cwd / "input", cwd / "materials", cwd):
        if d is not None and _dir_has_real_files(d) and (d / "case.json").is_file():
            return d / "case.json"
    return None


def extract_record_fields(raw: dict[str, Any], idx: int, default_prefix: str = "REF") -> dict[str, Any]:
    rid = str(raw.get("ref_id") or raw.get("id") or raw.get("record_id") or raw.get("uid") or f"{default_prefix}-{idx:03d}")
    rt = raw.get("title")
    title = str(rt[0]) if isinstance(rt, list) and rt else str(rt or raw.get("paper_title") or raw.get("TI") or raw.get("T1") or "").strip()
    doi, pmid = norm_doi(raw.get("doi") or raw.get("DOI") or raw.get("DO")), norm_id(raw.get("pmid") or raw.get("PMID"))
    pmcid, arxiv_id = norm_id(raw.get("pmcid") or raw.get("PMCID")), norm_id(raw.get("arxiv_id") or raw.get("arxiv"))
    year = parse_year(raw.get("year") or raw.get("pub_year") or raw.get("published_year") or raw.get("issued") or raw.get("PY"))
    epub_year = parse_year(raw.get("epub_year") or raw.get("online_year") or raw.get("created"))
    surname, given = parse_first_author(raw.get("authors") or raw.get("author") or raw.get("first_author") or raw.get("AU"))
    sflag = str(raw.get("record_status") or raw.get("status") or "").lower()
    tier_str = str(raw.get("tier") or raw.get("priority") or raw.get("role") or "").lower()
    ct = raw.get("container-title")
    venue = str(ct[0]) if isinstance(ct, list) and ct else str(raw.get("venue") or raw.get("journal") or ct or raw.get("JO") or "")
    ptype = str(raw.get("pub_type") or raw.get("publication_type") or raw.get("type") or "").lower()
    fraw = raw.get("facets") or raw.get("pico") or raw.get("concepts") or []
    return {
        "ref_id": rid, "title": title, "norm_title": norm_title(title),
        "abstract": str(raw.get("abstract") or raw.get("AB") or "").strip(),
        "keywords": _as_list(raw.get("keywords") or raw.get("mesh_terms") or raw.get("KW")),
        "facets": [f"{k}:{v}" for k, v in fraw.items() if v] if isinstance(fraw, dict) else _as_list(fraw),
        "doi": doi, "pmid": pmid, "pmcid": pmcid, "arxiv_id": arxiv_id, "year": year, "epub_year": epub_year,
        "first_author_surname": surname, "first_author_given": given,
        "language": str(raw.get("language") or raw.get("lang") or raw.get("LA") or "").strip().lower() or ("zh" if CJK_RE.search(title) else "en"),
        "venue": venue,
        "is_preprint": _bool_flag(raw.get("is_preprint")) or "preprint" in ptype or bool(arxiv_id) or doi.startswith(("10.1101/", "10.48550/arxiv", "10.21203/")) or any(pv in venue.lower() for pv in PREPRINT_VENUES),
        "is_anchor": _bool_flag(raw.get("is_anchor")) or _bool_flag(raw.get("is_seed")) or _bool_flag(raw.get("seed")) or tier_str in {"anchor", "seed", "core", "landmark"},
        "retracted": _bool_flag(raw.get("retracted")) or "retract" in sflag or "withdraw" in sflag,
        "unavailable_fulltext": _bool_flag(raw.get("unavailable_fulltext")) or "unavailable" in sflag or "paywall" in sflag,
        "source": str(raw.get("source") or raw.get("source_db") or venue or ""),
        "indexed_in": [s.lower() for s in _as_list(raw.get("indexed_in") or raw.get("source_db") or raw.get("source") or raw.get("databases"))],
        "backward_refs": _as_list(raw.get("references") or raw.get("backward_refs") or raw.get("cites")),
        "forward_cites": _as_list(raw.get("cited_by") or raw.get("forward_citations") or raw.get("citations")),
        "raw": raw,
    }


def load_tabular_records(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh, delimiter="\t" if path.suffix.lower() == ".tsv" else ",")]


def load_bib_records(path: Path) -> list[dict[str, Any]]:
    out = []
    for ent in re.split(r"(?m)^(?=@\w+\s*\{)", path.read_text(encoding="utf-8", errors="replace")):
        ent = ent.strip()
        if not ent.startswith("@"):
            continue
        mh = re.match(r"@\w+\s*\{\s*([^,\s]+)\s*,", ent)
        rec = {"ref_id": mh.group(1)} if mh else {}
        for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d{4}))", ent, re.S):
            rec[fm.group(1).lower()] = WS_RE.sub(" ", (fm.group(2) or fm.group(3) or fm.group(4) or "").strip())
        if rec:
            out.append(rec)
    return out


def load_ris_records(path: Path) -> list[dict[str, Any]]:
    out, cur, authors, kws = [], {}, [], []
    tmap = {"TI": "title", "T1": "title", "PY": "year", "Y1": "year", "DO": "doi", "AB": "abstract", "LA": "language", "JO": "venue", "JF": "venue", "T2": "venue", "ID": "ref_id"}
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", ln)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            if authors: cur["authors"] = authors
            if kws: cur["keywords"] = kws
            if cur: out.append(cur)
            cur, authors, kws = {}, [], []
        elif tag in {"AU", "A1"}: authors.append(val)
        elif tag == "KW": kws.append(val)
        elif tag in tmap: cur[tmap[tag]] = val
    return out + ([cur] if cur else [])


def extract_pdf_snippet(pdf_path: Path, max_chars: int = 1500) -> dict[str, Any]:
    pdftotext, text, method = shutil.which("pdftotext"), "", "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                text, method = proc.stdout.strip(), "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    if len(re.sub(r"\s+", "", text)) < 30:
        try:
            doc = importlib.import_module("fitz").open(str(pdf_path))
            fitz_txt = "\n".join((p.get_text("text") or "") for p in doc).strip()
            doc.close()
            if len(fitz_txt) > len(text):
                text, method = fitz_txt, "pymupdf"
        except Exception:
            pass
    return {"filename": pdf_path.name, "size_bytes": pdf_path.stat().st_size, "extraction_method": method, "needs_ocr": len(re.sub(r"\s+", "", text)) < 30, "preview": text[:max_chars]}


def match_candidate(cand: dict[str, Any], ref: dict[str, Any], threshold: float = 0.85) -> tuple[str | None, str | None]:
    for id_key, tier in (("doi", "exact_doi"), ("pmid", "exact_pmid"), ("pmcid", "exact_pmcid"), ("arxiv_id", "exact_arxiv")):
        cv, rv = cand.get(id_key, ""), ref.get(id_key, "")
        if cv and rv and cv == rv:
            if cand.get("norm_title") and ref.get("norm_title"):
                sim = title_jaccard(cand["norm_title"], ref["norm_title"])
                if sim < 0.55:
                    return None, f"identifier_conflict:{id_key}={cv}:title_sim={sim:.2f}"
            return tier, None
    if ids_conflict(cand, ref):
        return None, None
    if cand.get("norm_title") and ref.get("norm_title") and title_jaccard(cand["norm_title"], ref["norm_title"]) >= threshold:
        cy, ry = cand.get("year"), ref.get("year")
        a_ok = authors_compatible((cand.get("first_author_surname", ""), cand.get("first_author_given", "")), (ref.get("first_author_surname", ""), ref.get("first_author_given", "")))
        if a_ok and (cy is None or ry is None or abs(cy - ry) <= 1):
            return "title_author_year_match", ("year_drift_warning" if cy and ry and cy != ry else None)
    return None, None


def freeze_reference_set(raw_refs: list[dict[str, Any]], anchor_ids: set[str]) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    frozen, uncertainties, seen_ids, seen_titles = [], [], {}, {}
    dup_count = retracted_unavail = missing_meta = 0
    for idx, raw in enumerate(raw_refs, 1):
        rec = extract_record_fields(raw, idx, "REF")
        if rec["ref_id"] in anchor_ids or rec["doi"] in anchor_ids:
            rec["is_anchor"] = True
        dup = next((seen_ids[(k, rec[k])]["ref_id"] for k in ("doi", "pmid", "pmcid", "arxiv_id") if rec.get(k) and (k, rec[k]) in seen_ids), None)
        if not dup and rec["norm_title"] in seen_titles:
            for prev in seen_titles[rec["norm_title"]]:
                if not ids_conflict(rec, prev) and authors_compatible((rec["first_author_surname"], rec["first_author_given"]), (prev["first_author_surname"], prev["first_author_given"])) and (rec["year"] is None or prev["year"] is None or abs(rec["year"] - prev["year"]) <= 1):
                    dup = prev["ref_id"]
                    break
        if dup:
            dup_count += 1
            uncertainties.append({"issue_type": "duplicate_in_reference_set", "ref_id": rec["ref_id"], "description": f"Duplicate of {dup} removed from eligible denominator while preserving raw_reference_count.", "manual_review_target": f"reference:{rec['ref_id']} vs {dup}"})
            continue
        if rec["retracted"] or rec["unavailable_fulltext"]:
            retracted_unavail += 1
            uncertainties.append({"issue_type": "retracted_or_unavailable", "ref_id": rec["ref_id"], "description": f"Reference {rec['ref_id']} flagged retracted={rec['retracted']}, unavailable_fulltext={rec['unavailable_fulltext']}.", "manual_review_target": f"reference:{rec['ref_id']}"})
        if not (rec["doi"] or rec["pmid"] or rec["pmcid"] or rec["arxiv_id"] or rec["norm_title"]):
            missing_meta += 1
            uncertainties.append({"issue_type": "missing_metadata", "ref_id": rec["ref_id"], "description": f"Reference {rec['ref_id']} lacks both standard identifiers and title.", "manual_review_target": f"reference:{rec['ref_id']}"})
        for k in ("doi", "pmid", "pmcid", "arxiv_id"):
            if rec.get(k):
                seen_ids[(k, rec[k])] = rec
        if rec["norm_title"]:
            seen_titles.setdefault(rec["norm_title"], []).append(rec)
        frozen.append(rec)
    return frozen, {"raw_reference_count": len(raw_refs), "eligible_reference_count": len(frozen), "duplicate_count": dup_count, "retracted_or_unavailable_count": retracted_unavail, "missing_metadata_count": missing_meta, "anchor_seed_count": sum(1 for r in frozen if r["is_anchor"])}, uncertainties


def _parse_json_file(p: Path, rel: str, raw_refs: list[dict[str, Any]], query_rounds: list[dict[str, Any]], import_states: list[dict[str, Any]], graph_edges: list[dict[str, Any]]) -> None:
    obj = _try_json(p.read_text(encoding="utf-8", errors="replace"))
    lname = p.name.lower()
    if isinstance(obj, dict):
        if ("reference" in lname or "seed" in lname or "anchor" in lname) and isinstance(obj.get("records"), list):
            raw_refs.extend(obj["records"])
        elif isinstance(obj.get("reference_set"), list):
            raw_refs.extend(obj["reference_set"])
        if "import" in lname or "incremental_import_state" in obj or "state_id" in obj or "imported" in obj or (str(obj.get("status") or "").lower() == "pending" and isinstance(obj.get("records") or obj.get("results"), list)):
            import_states.append({"file": rel, **obj})
        if isinstance(obj.get("edges"), list):
            graph_edges.extend(e for e in obj["edges"] if isinstance(e, dict))
        if isinstance(obj.get("results"), list):
            query_rounds.append({"round_id": obj.get("round_id") or p.stem, "round_type": obj.get("round_type") or "initial_query", "query_string": obj.get("query_string") or obj.get("query") or "", "source_db": obj.get("source_db") or obj.get("source") or p.stem, "search_field": obj.get("search_field") or "unspecified", "time_window": obj.get("time_window") or "unspecified", "language_filter": obj.get("language_filter") or "", "exclude_preprints": obj.get("exclude_preprints", False), "excluded_candidates": obj.get("excluded_candidates") or obj.get("screened_out") or [], "results": obj["results"]})
        elif isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
            query_rounds.append({"round_id": p.stem, "round_type": "initial_query", "query_string": obj["message"].get("query", {}).get("search-terms", ""), "source_db": "crossref_local_snapshot", "search_field": "crossref_metadata", "time_window": "unspecified", "results": obj["message"]["items"]})
        elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
            query_rounds.append({"round_id": p.stem, "round_type": "initial_query", "query_string": obj.get("request", {}).get("queryString", ""), "source_db": "europepmc_local_snapshot", "search_field": "europepmc_metadata", "time_window": "unspecified", "results": obj["resultList"]["result"]})
    elif isinstance(obj, list):
        dicts = [x for x in obj if isinstance(x, dict)]
        if any(k in lname for k in ("ref", "gold", "seed", "anchor")): raw_refs.extend(dicts)
        elif any(k in lname for k in ("graph", "edge", "snowball")): graph_edges.extend(dicts)
        else: query_rounds.append({"round_id": p.stem, "round_type": "initial_query", "query_string": "", "source_db": p.stem, "results": dicts})


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path, task_path = input_dir / "case.json", input_dir / "task.md"
    case_data, case_json_status = {}, "missing"
    if case_path.exists():
        loaded = _try_json(case_path.read_text(encoding="utf-8", errors="replace"))
        case_data, case_json_status = (loaded, "ok") if isinstance(loaded, dict) else ({}, "invalid_json")
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""
    files_inventory, raw_refs, query_rounds, import_states, graph_edges, pdf_previews = [], [], [], [], [], []
    anchor_ids: set[str] = set()
    for key in ("anchor_ids", "seed_ids", "anchor_papers", "seed_set"):
        for item in case_data.get(key) or []:
            if isinstance(item, str): anchor_ids.update((item.strip(), norm_doi(item)))
            elif isinstance(item, dict):
                item["is_anchor"] = True
                raw_refs.append(item)
    for k, dst in (("reference_set", raw_refs), ("known_references", raw_refs), ("gold_references", raw_refs), ("references", raw_refs), ("search_rounds", query_rounds), ("query_rounds", query_rounds), ("queries", query_rounds), ("retrieval_rounds", query_rounds), ("incremental_import_states", import_states), ("import_states", import_states)):
        if isinstance(case_data.get(k), list):
            dst.extend(case_data[k])
    for key in ("reference_graph", "citation_graph", "snowball_edges"):
        val = case_data.get(key)
        edges = val if isinstance(val, list) else (val.get("edges") if isinstance(val, dict) else None)
        if isinstance(edges, list):
            graph_edges.extend(e for e in edges if isinstance(e, dict))

    iterator = sorted(input_dir.iterdir()) if input_dir.resolve() == Path.cwd().resolve() else sorted(input_dir.rglob("*"))
    for p in iterator:
        if not p.is_file() or p.name.startswith("."):
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size, "ext": p.suffix.lower()})
        if rel in ("case.json", "task.md", "result.json"):
            continue
        ext, lname = p.suffix.lower(), p.name.lower()
        if ext == ".json": _parse_json_file(p, rel, raw_refs, query_rounds, import_states, graph_edges)
        elif ext == ".jsonl":
            objs = [o for ln in p.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip() for o in [_try_json(ln)] if isinstance(o, dict)]
            (raw_refs if any(k in lname for k in ("ref", "gold", "seed")) else query_rounds).extend(objs if any(k in lname for k in ("ref", "gold", "seed")) else ([{"round_id": p.stem, "round_type": "initial_query", "source_db": p.stem, "results": objs}] if objs else []))
        elif ext in (".csv", ".tsv", ".bib", ".ris"):
            recs = load_tabular_records(p) if ext in (".csv", ".tsv") else (load_bib_records(p) if ext == ".bib" else load_ris_records(p))
            if any(k in lname for k in ("ref", "gold", "seed", "anchor")): raw_refs.extend(recs)
            elif ext in (".csv", ".tsv") and any(k in lname for k in ("graph", "edge", "citation")): graph_edges.extend(recs)
            else: query_rounds.append({"round_id": p.stem, "round_type": "initial_query", "query_string": "", "source_db": p.stem, "results": recs})
        elif ext == ".pdf": pdf_previews.append(extract_pdf_snippet(p))
    return {"case_id": str(case_data.get("case_id", "")), "case_json_status": case_json_status, "output_contract": case_data.get("output_contract", {}), "task_excerpt": task_text[:1000], "files_inventory": files_inventory, "raw_refs": raw_refs, "anchor_ids": anchor_ids, "query_rounds": query_rounds, "import_states": import_states, "graph_edges": graph_edges, "pdf_previews": pdf_previews, "case_data": case_data}


def _parse_time_window(tw: str) -> tuple[int | None, int | None]:
    years = [int(y) for y in YEAR_RE.findall(tw or "")]
    return (min(years), max(years)) if len(years) >= 2 else ((years[0], years[0]) if years else (None, None))


def _extract_query_terms(query_str: str) -> set[str]:
    return {t for t in norm_title(re.sub(r"\b(AND|OR|NOT|TITLE|ABS|TIAB|MESH|ALL|YEAR|PUB)\b", " ", query_str or "", flags=re.I)).split() if len(t) > 2 and t not in STOPWORDS}


def _compute_snowballing(frozen_refs: list[dict[str, Any]], keyword_covered_ids: set[str], graph_edges: list[dict[str, Any]]) -> dict[str, Any]:
    ref_ids = {r["ref_id"] for r in frozen_refs}
    doi_to_id = {r["doi"]: r["ref_id"] for r in frozen_refs if r["doi"]}
    resolve = lambda tok: tok.strip() if tok.strip() in ref_ids else doi_to_id.get(norm_doi(tok), tok.strip())
    adj_back, adj_fwd, edge_count = {}, {}, 0
    for r in frozen_refs:
        rid = r["ref_id"]
        for t in r.get("backward_refs", []):
            tgt = resolve(t); adj_back.setdefault(rid, set()).add(tgt); adj_fwd.setdefault(tgt, set()).add(rid); edge_count += 1
        for s in r.get("forward_cites", []):
            src = resolve(s); adj_fwd.setdefault(rid, set()).add(src); adj_back.setdefault(src, set()).add(rid); edge_count += 1
    for e in graph_edges:
        src, tgt = resolve(str(e.get("source") or e.get("from") or e.get("citing") or "")), resolve(str(e.get("target") or e.get("to") or e.get("cited") or ""))
        if src and tgt:
            fwd = str(e.get("type") or e.get("direction") or "cites").lower() in {"cited_by", "forward"}
            (adj_fwd if fwd else adj_back).setdefault(src, set()).add(tgt); (adj_back if fwd else adj_fwd).setdefault(tgt, set()).add(src); edge_count += 1
    kw_omitted = ref_ids - keyword_covered_ids
    back_hits = {t for s in keyword_covered_ids for t in (adj_back.get(s, set()) & kw_omitted)}
    fwd_hits = {t for s in keyword_covered_ids for t in (adj_fwd.get(s, set()) & kw_omitted)}
    union_hits = back_hits | fwd_hits
    elig, kw_n = len(ref_ids), len(keyword_covered_ids)
    comb_n = kw_n + len(union_hits)
    return {
        "graph_edges_count": edge_count, "keyword_covered_count": kw_n, "keyword_recall_rate": round(kw_n / elig, 6) if elig else 0.0,
        "backward_snowball_recoverable_count": len(back_hits), "backward_snowball_ids": sorted(back_hits),
        "forward_snowball_recoverable_count": len(fwd_hits), "forward_snowball_ids": sorted(fwd_hits),
        "snowball_union_recoverable_count": len(union_hits), "snowball_union_ids": sorted(union_hits),
        "combined_keyword_plus_snowball_count": comb_n, "combined_keyword_plus_snowball_recall": round(comb_n / elig, 6) if elig else 0.0,
        "keyword_blindspot_rescue_rate": round(len(union_hits) / len(kw_omitted), 6) if kw_omitted else 0.0,
        "unreached_by_keyword_and_snowball_ids": sorted(kw_omitted - union_hits),
    }


def _compute_pico_matrix(case_data: dict[str, Any], frozen_refs: list[dict[str, Any]], covered_by: dict[str, dict[str, Any]], query_rounds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pico_spec, facets_map = case_data.get("pico") or case_data.get("concepts") or {}, {}
    if isinstance(pico_spec, dict):
        for k, v in pico_spec.items():
            terms = _as_list(v) if not isinstance(v, str) else [t.strip() for t in re.split(r"[,;/]| OR ", v) if t.strip()]
            if terms: facets_map[str(k)] = [t.lower() for t in terms]
    elif isinstance(pico_spec, list):
        for idx, item in enumerate(pico_spec, 1):
            if isinstance(item, dict):
                terms = _as_list(item.get("terms") or item.get("synonyms") or item.get("keywords"))
                if terms: facets_map[str(item.get("facet") or item.get("name") or f"concept_{idx}")] = [t.lower() for t in terms]
    if not facets_map:
        for r in frozen_refs:
            for f in r.get("facets", []):
                key, _, val = f.partition(":")
                facets_map.setdefault(key.strip(), [])
                if val.strip().lower() and val.strip().lower() not in facets_map[key.strip()]:
                    facets_map[key.strip()].append(val.strip().lower())
    all_q = " ".join(str(r.get("query_string") or "").lower() for r in query_rounds)
    matrix = []
    for fname, terms in facets_map.items():
        matching, covered, omitted = [], [], []
        for r in frozen_refs:
            blob = " ".join([r["title"], r["abstract"], " ".join(r["keywords"]), " ".join(r["facets"])]).lower()
            if any(t in blob for t in terms) or any(fname.lower() in f.lower() for f in r["facets"]):
                matching.append(r["ref_id"])
                (covered if r["ref_id"] in covered_by else omitted).append(r["ref_id"])
        missing_terms = sorted({t for t in terms if t not in all_q})
        matrix.append({"facet": fname, "concept_terms": terms, "expected_ref_count": len(matching), "covered_ref_count": len(covered), "omitted_ref_ids": omitted, "facet_recall_rate": round(len(covered) / len(matching), 6) if matching else None, "missing_terms_in_queries": missing_terms, "has_query_gap": bool(omitted and missing_terms)})
    return matrix


def _attr(cat: str, rc_code: str, axis: str, qid: str, field: str, src: str, ev: str) -> dict[str, Any]:
    return {"miss_category": cat, "root_cause_code": rc_code, "leakage_axis": axis, "attributed_query_id": qid, "attributed_field": field, "attributed_source": src, "root_cause_evidence": ev}


def _classify_omitted_ref(ref: dict[str, Any], search_rounds: list[dict[str, Any]], pending_imports: set[str], screened_out_map: dict[str, str]) -> dict[str, Any]:
    rid, q0 = ref["ref_id"], str(search_rounds[0]["round_id"]) if search_rounds else "NONE"
    if ref["retracted"] or ref["unavailable_fulltext"]:
        return _attr("retracted_or_unavailable", "identifier_or_access_gap", "access_or_retraction", q0, "record_status", ref["source"] or "frozen_reference_set", f"Reference {rid} flagged retracted={ref['retracted']}, unavailable_fulltext={ref['unavailable_fulltext']}.")
    if rid in screened_out_map:
        return _attr("screening_false_exclusion", "boolean_exclusion", "screening_filter", screened_out_map[rid], "screening_decision", "local_screening_log", f"Reference {rid} retrieved in {screened_out_map[rid]} but removed in excluded_candidates.")
    if rid in pending_imports:
        return _attr("incremental_import_pending", "db_index_gap", "incremental_import", "PENDING_IMPORT", "import_batch", "organizer_local_import", f"Reference {rid} resides in pending incremental_import_state shard.")
    if not (ref["doi"] or ref["pmid"] or ref["pmcid"] or ref["arxiv_id"] or ref["norm_title"]):
        return _attr("identifier_anomaly_or_conflict", "identifier_or_access_gap", "identifier_anomaly", q0, "identifiers", ref["source"] or "frozen_reference_set", f"Reference {rid} lacks standard identifiers (DOI/PMID/PMCID/arXiv) and title.")

    ref_yr = ref.get("epub_year") or ref.get("year")
    queried_dbs = {str(r.get("source_db") or "").lower() for r in search_rounds if r.get("source_db")}
    lang_rounds = [r for r in search_rounds if r.get("language_filter")]
    if lang_rounds and ref["language"] not in {"en", "english", ""} and ref["language"] not in str(lang_rounds[0].get("language_filter", "")).lower():
        r0 = lang_rounds[0]
        return _attr("query_synonym_miss", "boolean_exclusion", "language_filter", str(r0.get("round_id") or "Q1"), "language_filter", str(r0.get("source_db") or "unknown"), f"Query {r0.get('round_id')} restricted language_filter={r0.get('language_filter')!r}, excluding {rid} (language={ref['language']!r}).")
    pre_rounds = [r for r in search_rounds if _bool_flag(r.get("exclude_preprints"))]
    if pre_rounds and ref["is_preprint"]:
        r0 = pre_rounds[0]
        return _attr("source_db_not_indexed", "boolean_exclusion", "preprint_filter", str(r0.get("round_id") or "Q1"), "publication_type", str(r0.get("source_db") or "unknown"), f"Query {r0.get('round_id')} applied exclude_preprints=True, filtering out preprint {rid} (venue={ref['venue']!r}).")
    bounded_tw = [(r, *tw) for r in search_rounds for tw in [_parse_time_window(str(r.get("time_window") or ""))] if tw[0] is not None and tw[1] is not None]
    if bounded_tw and ref_yr is not None and all(ref_yr < lo or ref_yr > hi for _, lo, hi in bounded_tw):
        r0, lo, hi = bounded_tw[0]
        return _attr("time_window_truncation", "date_cutoff", "time_window", str(r0.get("round_id") or "Q1"), "publication_year", str(r0.get("source_db") or "unknown"), f"Bounded query windows (e.g., {r0.get('round_id')} {lo}-{hi}) excluded {rid} (year={ref_yr}).")
    if ref["indexed_in"] and queried_dbs and all(db not in queried_dbs for db in ref["indexed_in"]):
        r0 = search_rounds[0] if search_rounds else {}
        return _attr("source_db_not_indexed", "db_index_gap", "database_coverage", str(r0.get("round_id") or "Q1"), "source_db", ",".join(sorted(queried_dbs)), f"Reference {rid} indexed in {ref['indexed_in']}, absent from queried DBs {sorted(queried_dbs)}.")

    blob = norm_title(" ".join([ref["title"], ref["abstract"], " ".join(ref["keywords"]), ref["venue"]]))
    for r in search_rounds:
        for grp in NOT_CLAUSE_RE.findall(str(r.get("query_string") or "")):
            hit_toks = [t for t in norm_title(" ".join(grp)).split() if len(t) > 2 and t in blob]
            if hit_toks:
                return _attr("screening_false_exclusion", "boolean_exclusion", "boolean_exclusion", str(r.get("round_id") or "Q1"), "boolean_not", str(r.get("source_db") or "unknown"), f"Query {r.get('round_id')} boolean NOT clause excluded terms {hit_toks} present in {rid}.")

    title_only = [r for r in search_rounds if "title" in str(r.get("search_field") or "").lower() and "abstract" not in str(r.get("search_field") or "").lower()]
    if title_only:
        r0 = title_only[0]
        q_terms, abs_kw = _extract_query_terms(str(r0.get("query_string") or "")), norm_title(ref["abstract"] + " " + " ".join(ref["keywords"]))
        matched_abs = sorted(t for t in q_terms if t in abs_kw and t not in ref["norm_title"])
        if matched_abs or (ref["abstract"] and q_terms and not (q_terms & set(ref["norm_title"].split()))):
            return _attr("field_restriction_too_narrow", "query_term_gap", "search_field", str(r0.get("round_id") or "Q1"), str(r0.get("search_field") or "title_only"), str(r0.get("source_db") or "unknown"), f"Query {r0.get('round_id')} restricted search_field={r0.get('search_field')!r}; terms {matched_abs or sorted(q_terms)[:3]} occur in abstract/keywords.")

    if search_rounds:
        r0 = search_rounds[0]
        q_terms = _extract_query_terms(str(r0.get("query_string") or ""))
        ref_terms = [t for t in (ref["norm_title"] + " " + norm_title(" ".join(ref["keywords"]))).split() if len(t) > 3 and t not in STOPWORDS]
        return _attr("query_synonym_miss", "query_term_gap", "vocabulary_synonym", str(r0.get("round_id") or "Q1"), str(r0.get("search_field") or "title_abstract"), str(r0.get("source_db") or "unknown"), f"Query {r0.get('round_id')} ({r0.get('query_string')!r}) lacks reference vocabulary tokens {[t for t in ref_terms if t not in q_terms][:5]}.")
    return _attr("other", "query_term_gap", "unspecified", "NONE", "unspecified", ref["source"] or "local_corpus", f"No search round matched reference {rid} in local snapshot.")


def _build_refined_queries(omitted_items: list[dict[str, Any]], frozen_by_id: dict[str, dict[str, Any]], search_rounds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_axis: dict[str, list[dict[str, Any]]] = {}
    for o in omitted_items:
        by_axis.setdefault(o.get("leakage_axis", "other"), []).append(o)
    base_q = str(search_rounds[0].get("query_string") or "") if search_rounds else ""
    proposals = []
    if "vocabulary_synonym" in by_axis or "search_field" in by_axis:
        targets = by_axis.get("vocabulary_synonym", []) + by_axis.get("search_field", [])
        syns = list(dict.fromkeys(w for t in targets for w in norm_title(frozen_by_id.get(t["ref_id"], {}).get("title", "")).split() if len(w) > 4 and w not in STOPWORDS and w not in base_q.lower()))[:6]
        clause = " OR ".join(f'"{w}"' for w in syns) or '"variant_term"'
        proposals.append({"proposal_id": "PROP-VOCAB-FIELD", "target_omitted_ref_ids": [t["ref_id"] for t in targets], "proposed_query": f"({base_q or 'CORE_CONCEPT'}) AND ({clause})[Title/Abstract]", "search_field": "title_abstract_keywords", "expected_new_hits": len(targets), "precision_guard_strategy": "Keep core PICO AND-intersection intact and restrict expanded synonyms to Title/Abstract (not unfielded fulltext).", "estimated_noise_risk": "low"})
    if "time_window" in by_axis:
        targets = by_axis["time_window"]
        yrs = [frozen_by_id[t["ref_id"]]["year"] for t in targets if frozen_by_id.get(t["ref_id"], {}).get("year")]
        proposals.append({"proposal_id": "PROP-TIME-WINDOW", "target_omitted_ref_ids": [t["ref_id"] for t in targets], "proposed_query": f"({base_q or 'CORE_CONCEPT'})[Title/Abstract] AND pub_year:[{min(yrs) if yrs else 'earliest'} TO *]", "search_field": "publication_year", "expected_new_hits": len(targets), "precision_guard_strategy": "Extend date boundary only for exact truncated landmark years while keeping original PICO terms unchanged.", "estimated_noise_risk": "low"})
    if "preprint_filter" in by_axis or "database_coverage" in by_axis:
        targets = by_axis.get("preprint_filter", []) + by_axis.get("database_coverage", [])
        dbs = sorted({db for t in targets for db in frozen_by_id.get(t["ref_id"], {}).get("indexed_in", [])})
        proposals.append({"proposal_id": "PROP-DB-PREPRINT", "target_omitted_ref_ids": [t["ref_id"] for t in targets], "proposed_query": f"({base_q or 'CORE_CONCEPT'})[Title/Abstract] (include preprints / target DBs: {', '.join(dbs) or 'EuropePMC+arXiv'})", "search_field": "source_db_and_pub_type", "expected_new_hits": len(targets), "precision_guard_strategy": "Restrict preprint/extra-DB sweep to exact Title/Abstract core PICO terms + 1-hop citation snowballing.", "estimated_noise_risk": "medium"})
    if "language_filter" in by_axis:
        targets = by_axis["language_filter"]
        langs = sorted({frozen_by_id.get(t["ref_id"], {}).get("language", "non-en") for t in targets})
        proposals.append({"proposal_id": "PROP-LANGUAGE", "target_omitted_ref_ids": [t["ref_id"] for t in targets], "proposed_query": f"({base_q or 'CORE_CONCEPT'})[Title/Abstract] with language_filter=ALL ({', '.join(langs)})", "search_field": "language_filter", "expected_new_hits": len(targets), "precision_guard_strategy": "Lift English-only filter only with translated core PICO terms or English-title metadata matching.", "estimated_noise_risk": "low"})
    return proposals


def analyze(input_dir: Path, title_threshold: float = 0.85) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    frozen_refs, ref_summary, uncertainties = freeze_reference_set(inv["raw_refs"], inv["anchor_ids"])
    frozen_by_id = {r["ref_id"]: r for r in frozen_refs}
    for pdfp in inv["pdf_previews"]:
        if pdfp.get("needs_ocr"):
            uncertainties.append({"issue_type": "scanned_pdf_needs_ocr", "description": f"PDF {pdfp['filename']} yielded <30 chars of text; OCR required.", "manual_review_target": f"file:{pdfp['filename']}"})

    covered_by, keyword_covered_ids, round_progression, db_hits, db_raw_total, db_rounds = {}, set(), [], {}, {}, {}
    import_only_hits, pending_imports, screened_out_map, all_rounds = set(), set(), {}, list(inv["query_rounds"])

    for ist in inv["import_states"]:
        recs = ist.get("records") or ist.get("results") or []
        if str(ist.get("status") or "").lower() == "pending" or ist.get("imported") is False:
            for c_idx, raw_c in enumerate(recs, 1):
                if isinstance(raw_c, dict):
                    cand = extract_record_fields(raw_c, c_idx, "PEND")
                    pending_imports.update(ref["ref_id"] for ref in frozen_refs if match_candidate(cand, ref, title_threshold)[0])
            uncertainties.append({"issue_type": "incremental_import_pending", "description": f"Incremental import batch {ist.get('state_id') or ist.get('file')} is pending/unimported.", "manual_review_target": f"import:{ist.get('state_id') or ist.get('file')}"})
        elif isinstance(recs, list):
            all_rounds.append({"round_id": str(ist.get("state_id") or ist.get("file") or "import_state"), "round_type": "incremental_import", "query_string": "[LOCAL_INCREMENTAL_IMPORT]", "source_db": str(ist.get("source_db") or "organizer_local_import"), "results": recs})

    elig = ref_summary["eligible_reference_count"]
    for r_idx, rnd in enumerate(all_rounds, 1):
        rid = str(rnd.get("round_id") or f"R{r_idx}")
        rtype = str(rnd.get("round_type") or ("initial_query" if r_idx == 1 else "supplemental_query"))
        if rtype not in ("initial_query", "supplemental_query", "incremental_import"):
            rtype = "supplemental_query"
        sdb, results = str(rnd.get("source_db") or "unknown"), rnd.get("results") or []
        for exc_idx, raw_exc in enumerate(rnd.get("excluded_candidates") or [], 1):
            if isinstance(raw_exc, dict):
                ec = extract_record_fields(raw_exc, exc_idx, f"{rid}-EXC")
                for ref in frozen_refs:
                    if match_candidate(ec, ref, title_threshold)[0]:
                        screened_out_map[ref["ref_id"]] = rid
        new_hits = dup_hits = total_matches = 0
        for c_idx, raw_c in enumerate(results, 1):
            if not isinstance(raw_c, dict):
                continue
            cand = extract_record_fields(raw_c, c_idx, f"{rid}-HIT")
            for ref in frozen_refs:
                tier, note = match_candidate(cand, ref, title_threshold)
                if note and note.startswith("identifier_conflict"):
                    uncertainties.append({"issue_type": "identifier_anomaly_or_conflict", "ref_id": ref["ref_id"], "description": f"Match conflict in {rid} against {ref['ref_id']}: {note}", "manual_review_target": f"round:{rid} vs reference:{ref['ref_id']}"})
                    continue
                if tier:
                    total_matches += 1
                    if rtype != "incremental_import":
                        keyword_covered_ids.add(ref["ref_id"])
                        db_hits.setdefault(sdb, set()).add(ref["ref_id"])
                    if ref["ref_id"] not in covered_by:
                        covered_by[ref["ref_id"]] = {"first_round_id": rid, "round_type": rtype, "match_tier": tier, "note": note, "candidate_id": cand["ref_id"]}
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
            uncertainties.append({"issue_type": "empty_spin_round", "description": f"Supplemental round {rid} yielded 0 new unique reference hits (duplicate_hits={dup_hits}); omission did NOT decrease.", "manual_review_target": f"round:{rid}"})
        round_progression.append({"round_id": rid, "round_type": rtype, "query_string": str(rnd.get("query_string") or ""), "source_db": sdb, "search_field": str(rnd.get("search_field") or ""), "time_window": str(rnd.get("time_window") or ""), "raw_result_count": len(results), "new_unique_hits": new_hits, "duplicate_hits": dup_hits, "cumulative_covered": len(covered_by), "marginal_recall_gain": round(new_hits / elig, 6) if elig else 0.0, "precision_proxy": round(total_matches / len(results), 6) if results else 0.0, "is_empty_spin": is_spin, "reported_omission_decreased": new_hits > 0})

    db_matrix = []
    for sdb in sorted(db_rounds):
        hits = db_hits.get(sdb, set())
        unique_ids = sorted(hits - set().union(*(oh for odb, oh in db_hits.items() if odb != sdb)))
        raw_tot = db_raw_total.get(sdb, 0)
        db_matrix.append({"source_db": sdb, "rounds": db_rounds[sdb], "total_raw_results": raw_tot, "covered_count": len(hits), "db_recall_rate": round(len(hits) / elig, 6) if elig else 0.0, "unique_covered_count": len(unique_ids), "unique_ref_ids": unique_ids, "unique_marginal_recall": round(len(unique_ids) / elig, 6) if elig else 0.0, "overlap_with_other_dbs_count": len(hits) - len(unique_ids), "leave_one_out_recall_drop": round(len(unique_ids) / elig, 6) if elig else 0.0, "precision_proxy": round(len(hits) / raw_tot, 6) if raw_tot else 0.0})

    anchors = [r for r in frozen_refs if r["is_anchor"]]
    anchor_cov, anchor_omit = [r["ref_id"] for r in anchors if r["ref_id"] in covered_by], [r["ref_id"] for r in anchors if r["ref_id"] not in covered_by]
    search_rounds_only = [r for r in all_rounds if r.get("round_type") != "incremental_import"]
    cov_n, omit_n = len(covered_by), elig - len(covered_by)
    item_matrix, omitted_items, leakage_counts, taxonomy_counts = [], [], {}, {}
    for ref in frozen_refs:
        hit = covered_by.get(ref["ref_id"])
        item_matrix.append({"ref_id": ref["ref_id"], "title": ref["title"], "doi": ref["doi"], "year": ref["year"], "is_anchor": ref["is_anchor"], "status": "covered" if hit else "omitted", "first_round_id": hit["first_round_id"] if hit else None, "match_tier": hit["match_tier"] if hit else "unmatched"})
        if not hit:
            attr = _classify_omitted_ref(ref, search_rounds_only, pending_imports, screened_out_map)
            leakage_counts[attr["leakage_axis"]] = leakage_counts.get(attr["leakage_axis"], 0) + 1
            taxonomy_counts[attr["root_cause_code"]] = taxonomy_counts.get(attr["root_cause_code"], 0) + 1
            omitted_items.append({"ref_id": ref["ref_id"], "title": ref["title"], "year": ref["year"], "is_anchor": ref["is_anchor"], "preliminary_category": attr["miss_category"], **attr})

    has_blocking = (elig == 0 or ref_summary["retracted_or_unavailable_count"] > 0 or ref_summary["missing_metadata_count"] > 0 or any(u.get("issue_type") in {"identifier_anomaly_or_conflict", "empty_spin_round", "scanned_pdf_needs_ocr", "incremental_import_pending"} for u in uncertainties) or inv["case_json_status"] == "invalid_json")
    return {
        "case_id": inv["case_id"], "case_json_status": inv["case_json_status"], "status": "partial" if has_blocking else "success",
        "output_contract": inv["output_contract"], "local_boundary": {"mode": "local_source_bound", "live_remote_coverage": "not_checked_offline", "files_count": len(inv["files_inventory"])},
        "files_inventory": inv["files_inventory"], "pdf_previews": inv["pdf_previews"], "reference_set_summary": ref_summary,
        "coverage_metrics": {"covered_count": cov_n, "omitted_count": omit_n, "eligible_reference_count": elig, "coverage_rate": round(cov_n / elig, 6) if elig > 0 else 0.0, "omission_rate": round(omit_n / elig, 6) if elig > 0 else 0.0, "query_strategy_covered_count": len(keyword_covered_ids), "incremental_import_only_count": len(import_only_hits)},
        "anchor_seed_recall": {"anchor_total": len(anchors), "anchor_covered": len(anchor_cov), "anchor_omitted": len(anchor_omit), "anchor_recall_rate": round(len(anchor_cov) / len(anchors), 6) if anchors else None, "covered_anchor_ids": anchor_cov, "omitted_anchor_ids": anchor_omit},
        "pico_concept_coverage_matrix": _compute_pico_matrix(inv["case_data"], frozen_refs, covered_by, search_rounds_only),
        "database_contribution_matrix": db_matrix, "snowballing_analysis": _compute_snowballing(frozen_refs, keyword_covered_ids, inv["graph_edges"]),
        "leakage_attribution": leakage_counts, "root_cause_taxonomy": taxonomy_counts,
        "refined_query_proposals": _build_refined_queries(omitted_items, frozen_by_id, search_rounds_only), "round_progression": round_progression,
        "frozen_references": [{k: v for k, v in r.items() if k != "raw"} for r in frozen_refs],
        "item_status_matrix": item_matrix, "omitted_candidates": omitted_items, "uncertainties": uncertainties,
    }


def build_result_payload(report: dict[str, Any]) -> dict[str, Any]:
    """Assemble 100%-symmetric result.json matching TOP_LEVEL_KEYS."""
    cm = report["coverage_metrics"]
    evidence = [{"element_id": r["ref_id"], "source_document_id": "case.json", "locator": f"frozen_references[{idx}]", "verbatim_excerpt": str(r.get("title") or r.get("ref_id"))} for idx, r in enumerate(report.get("frozen_references", [])[:6]) if str(r.get("title") or r.get("ref_id")).strip()]
    if not evidence:
        evidence = [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "case_id", "verbatim_excerpt": str(report.get("case_id", ""))}]
    return {
        "case_id": str(report.get("case_id", "")), "status": report["status"],
        "status_reason": f"Covered {cm['covered_count']}/{cm['eligible_reference_count']} frozen references; {cm['omitted_count']} omitted.",
        "result": {
            "reference_set_summary": report["reference_set_summary"], "coverage_metrics": cm, "anchor_seed_recall": report["anchor_seed_recall"],
            "pico_concept_coverage_matrix": report["pico_concept_coverage_matrix"], "database_contribution_matrix": report["database_contribution_matrix"],
            "snowballing_analysis": report["snowballing_analysis"], "leakage_attribution": report["leakage_attribution"],
            "root_cause_taxonomy": report["root_cause_taxonomy"], "refined_query_proposals": report["refined_query_proposals"],
            "round_progression": report["round_progression"], "item_status_matrix": report["item_status_matrix"], "omitted_items": report["omitted_candidates"],
            "residual_omissions_summary": {"residual_omitted_count": cm["omitted_count"], "live_remote_coverage": report["local_boundary"]["live_remote_coverage"]},
        },
        "evidence": evidence, "uncertainties": report["uncertainties"],
    }


def render_markdown(report: dict[str, Any]) -> str:
    m, rs, anc, sb = report["coverage_metrics"], report["reference_set_summary"], report["anchor_seed_recall"], report["snowballing_analysis"]
    lines = [
        f"# Coverage & Omission Analysis (`{report['case_id']}`)", "",
        f"- Status: **{report['status']}** | Raw: **{rs['raw_reference_count']}** | Eligible: **{rs['eligible_reference_count']}** | Dups: **{rs['duplicate_count']}**",
        f"- Covered: **{m['covered_count']}** ({m['coverage_rate']*100:.2f}%) | Omitted: **{m['omitted_count']}** ({m['omission_rate']*100:.2f}%)",
        f"- Anchor recall: **{anc['anchor_covered']}/{anc['anchor_total']}** | Snowballing rescue: **+{sb['snowball_union_recoverable_count']}**",
        "", "## Per-Database Unique Contribution", "| Source DB | Covered | Recall | Unique Hits | Unique Marginal Recall | Precision Proxy |", "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    lines.extend(f"| {db['source_db']} | {db['covered_count']} | {db['db_recall_rate']*100:.1f}% | {db['unique_covered_count']} | {db['unique_marginal_recall']*100:.1f}% | {db['precision_proxy']*100:.1f}% |" for db in report["database_contribution_matrix"])
    lines.extend(["", "## Round Progression", "| Round ID | Type | Source | New Hits | Dup Hits | Marginal Gain | Empty Spin? |", "| --- | --- | --- | ---: | ---: | ---: | --- |"])
    lines.extend(f"| {r['round_id']} | {r['round_type']} | {r['source_db']} | {r['new_unique_hits']} | {r['duplicate_hits']} | {r['marginal_recall_gain']*100:.1f}% | {r['is_empty_spin']} |" for r in report["round_progression"])
    lines.extend(["", "## Omitted Reference Items"])
    lines.extend([f"- `{o['ref_id']}` ({o['year']}): {o['title']} [{o['miss_category']} / {o['root_cause_code']}] — {o['root_cause_evidence']}" for o in report["omitted_candidates"]] or ["- None"])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze search coverage and omissions from local sources.")
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--md-out", default="")
    parser.add_argument("--emit-result", type=Path, default=None, help="Optional symmetric result.json output path")
    parser.add_argument("--title-threshold", type=float, default=0.85)
    args = parser.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    out_path = args.out or (Path("/app/work/coverage_analysis.json") if Path("/app").exists() else Path("./work/coverage_analysis.json"))
    res = analyze(in_dir, title_threshold=args.title_threshold)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out); md_p.parent.mkdir(parents=True, exist_ok=True); md_p.write_text(render_markdown(res), encoding="utf-8")
    if args.emit_result:
        args.emit_result.parent.mkdir(parents=True, exist_ok=True); args.emit_result.write_text(json.dumps(build_result_payload(res), ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "coverage_metrics": res["coverage_metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
