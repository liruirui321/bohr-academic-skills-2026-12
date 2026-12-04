#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency (Python 3.9+ stdlib) multi-round academic search planner,
multi-facet Boolean + synonym/MeSH matrix generator, cross-database deduplicator,
conflict auditor, and deterministic facet scorer for challenge-a2909a72.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import zlib
from pathlib import Path
from typing import Any

PLANNER_VERSION = "2.0.0"

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
ARXIV_VER_RE = re.compile(r"^(?:arxiv:)?(.+?)(v\d+)$", re.I)
ARXIV_PREFIX_RE = re.compile(r"^arxiv:", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff\s]+")
WS_RE = re.compile(r"\s+")

BUILTIN_EXPANSIONS: dict[str, list[str]] = {
    "solid electrolyte": ["solid-state electrolyte", "SSE", "inorganic solid electrolyte", "固态电解质"],
    "garnet": ["LLZO", "Li7La3Zr2O12", "garnet-type", "石榴石型"],
    "interfacial resistance": ["interface impedance", "interfacial impedance", "charge transfer resistance", "界面阻抗"],
    "dendrite": ["lithium dendrite", "dendrite growth", "dendritic", "枝晶"],
    "machine learning": ["deep learning", "neural network", "ML", "机器学习"],
    "large language model": ["LLM", "foundation model", "transformer", "大语言模型"],
    "retrieval": ["information retrieval", "literature search", "RAG", "文献检索"],
    "electrochemical": ["electrochemistry", "cyclic voltammetry", "EIS", "电化学"],
    "catalyst": ["electrocatalyst", "catalytic", "catalysis", "催化剂"],
    "battery": ["lithium-ion battery", "Li-ion", "secondary battery", "电池"],
}


def resolve_input_dir(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir() and any(cand.iterdir()):
            return cand
    if (Path.cwd() / "case.json").exists():
        return Path.cwd()
    return Path(explicit) if explicit else (Path.cwd() / "__no_input__")


def resolve_default_out(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    return DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()


def norm_id(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val)).upper().strip()


def parse_arxiv(val: Any) -> str:
    if not val:
        return ""
    s = ARXIV_PREFIX_RE.sub("", str(val).strip())
    m = ARXIV_VER_RE.match(s)
    return (m.group(1) if m else s).lower()


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = NON_ALNUM_RE.sub(" ", str(val).lower())
    return WS_RE.sub(" ", s).strip()


def title_jaccard(t1: str, t2: str) -> float:
    s1 = set(norm_title(t1).split())
    s2 = set(norm_title(t2).split())
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def first_author_surname(authors: Any) -> str:
    if not authors:
        return ""
    if isinstance(authors, list) and authors:
        first = authors[0]
        name = str(first.get("family") or first.get("last") or first.get("name") or "") if isinstance(first, dict) else str(first)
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
        parts = val.get("date-parts", [[]])[0]
        if parts:
            try:
                return int(parts[0])
            except (ValueError, TypeError):
                return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def extract_pdf_snippet(pdf_path: Path, max_chars: int = 1600) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    text = ""
    method = "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                text = proc.stdout[:max_chars]
                method = "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    if not text:
        try:
            raw = pdf_path.read_bytes()
            streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL)
            parts: list[str] = []
            for st in streams:
                data = st
                try:
                    data = zlib.decompress(st)
                except zlib.error:
                    pass
                lits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data)
                if lits:
                    parts.append(" ".join(x.decode("latin-1", errors="replace") for x in lits))
            if parts:
                text = "\n".join(parts)[:max_chars]
                method = "stdlib_fallback"
        except OSError:
            pass
    return {"path": str(pdf_path), "size_bytes": pdf_path.stat().st_size, "method": method, "snippet": text}


def extract_records_from_payload(payload: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                if item.get("error") or item.get("status_code") in (429, 500, 502, 503, 504):
                    errors.append(item)
                else:
                    records.append(item)
    elif isinstance(payload, dict):
        if payload.get("error") or payload.get("status_code") in (429, 500, 502, 503, 504):
            errors.append(payload)
        if isinstance(payload.get("message"), dict) and isinstance(payload["message"].get("items"), list):
            records.extend(x for x in payload["message"]["items"] if isinstance(x, dict))
        if isinstance(payload.get("resultList"), dict) and isinstance(payload["resultList"].get("result"), list):
            records.extend(x for x in payload["resultList"]["result"] if isinstance(x, dict))
        for key in ("records", "items", "results", "entries", "articles", "papers"):
            if isinstance(payload.get(key), list):
                records.extend(x for x in payload[key] if isinstance(x, dict))
        if not records and any(k in payload for k in ("title", "doi", "DOI", "pmid", "PMID")):
            records.append(payload)
    return records, errors


def normalize_hit(raw: dict[str, Any], idx: int, source_db: str, round_id: str, channel: str, locator: str) -> dict[str, Any]:
    title_raw = raw.get("title") or raw.get("paper_title") or ""
    if isinstance(title_raw, list):
        title = str(title_raw[0]) if title_raw else ""
    else:
        title = str(title_raw).strip()
    abstract = str(raw.get("abstract") or raw.get("abstractText") or raw.get("summary") or "").strip()
    keywords_raw = raw.get("keywords") or []
    kw_str = " ".join(str(x) for x in keywords_raw) if isinstance(keywords_raw, list) else str(keywords_raw)

    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    pmid = norm_id(raw.get("pmid") or raw.get("PMID"))
    pmcid = norm_id(raw.get("pmcid") or raw.get("PMCID"))
    arxiv_id = parse_arxiv(raw.get("arxiv_id") or raw.get("arxiv"))
    year = parse_year(raw.get("year") or raw.get("pub_year") or raw.get("published_year") or raw.get("issued") or raw.get("firstPublicationDate"))
    surname = first_author_surname(raw.get("authors") or raw.get("author") or raw.get("authorString"))
    venue = str(raw.get("journal") or raw.get("venue") or raw.get("container-title") or "")
    if isinstance(raw.get("container-title"), list):
        venue = str(raw["container-title"][0]) if raw["container-title"] else ""

    if doi:
        ckey = f"doi:{doi}"
    elif pmid:
        ckey = f"pmid:{pmid}"
    elif pmcid:
        ckey = f"pmcid:{pmcid}"
    elif arxiv_id:
        ckey = f"arxiv:{arxiv_id}"
    else:
        ckey = f"tay:{norm_title(title)}|{surname}|{year or 'unk'}"

    return {
        "hit_index": idx,
        "canonical_key": ckey,
        "title": title,
        "norm_title": norm_title(title),
        "abstract": abstract,
        "keywords": kw_str,
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "arxiv_id": arxiv_id,
        "year": year,
        "first_author_surname": surname,
        "venue": venue,
        "provenance": {
            "source_db": source_db,
            "round_id": round_id,
            "source_channel": channel,
            "locator": locator,
        },
        "raw": raw,
    }


def match_candidates(a: dict[str, Any], b: dict[str, Any], thresh: float = 0.88) -> str:
    if a["doi"] and b["doi"] and a["doi"] == b["doi"]:
        return "exact_doi"
    if a["pmid"] and b["pmid"] and a["pmid"] == b["pmid"]:
        return "exact_pmid"
    if a["pmcid"] and b["pmcid"] and a["pmcid"] == b["pmcid"]:
        return "exact_pmcid"
    if a["arxiv_id"] and b["arxiv_id"] and a["arxiv_id"] == b["arxiv_id"]:
        return "exact_arxiv"
    if a["norm_title"] and b["norm_title"]:
        if a["norm_title"] == b["norm_title"] and (
            not a["first_author_surname"] or not b["first_author_surname"] or a["first_author_surname"] == b["first_author_surname"]
        ):
            return "exact_title_author"
        if title_jaccard(a["title"], b["title"]) >= thresh and a["first_author_surname"] and a["first_author_surname"] == b["first_author_surname"]:
            return "fuzzy_title_author"
    return ""


def parse_facets(case_data: dict[str, Any], task_text: str = "") -> list[dict[str, Any]]:
    raw_facets = case_data.get("research_facets") or case_data.get("facets") or []
    facets: list[dict[str, Any]] = []
    if isinstance(raw_facets, list):
        for idx, f in enumerate(raw_facets):
            if isinstance(f, dict):
                fid = str(f.get("facet_id") or f.get("id") or f"F{idx+1}")
                terms = [str(t).strip() for t in (f.get("terms") or f.get("keywords") or []) if str(t).strip()]
                if terms:
                    facets.append({"facet_id": fid, "label": str(f.get("label") or fid), "terms": terms})
            elif isinstance(f, str) and f.strip():
                facets.append({"facet_id": f"F{idx+1}", "label": f.strip(), "terms": [f.strip()]})
    elif isinstance(raw_facets, dict):
        for idx, (k, v) in enumerate(raw_facets.items()):
            terms = [str(t).strip() for t in (v if isinstance(v, list) else [v]) if str(t).strip()]
            if terms:
                facets.append({"facet_id": f"F{idx+1}", "label": str(k), "terms": terms})

    if not facets:
        q = str(case_data.get("research_question") or case_data.get("query") or case_data.get("topic") or task_text[:200] or "")
        tokens = [w for w in re.findall(r"[A-Za-z0-9\u4e00-\u9fff-]{3,}", q) if w.lower() not in {"and", "the", "for", "with", "from", "into", "about", "that", "this", "search", "literature"}]
        if tokens:
            for idx, tok in enumerate(tokens[:4]):
                facets.append({"facet_id": f"F{idx+1}", "label": tok, "terms": [tok]})
    return facets


def build_facet_synonym_matrix(facets: list[dict[str, Any]]) -> dict[str, Any]:
    matrix: list[dict[str, Any]] = []
    general_clauses: list[str] = []
    pubmed_clauses: list[str] = []
    epmc_clauses: list[str] = []

    for f in facets:
        core = list(f["terms"])
        expanded: list[str] = []
        for t in core:
            tl = t.lower()
            if tl in BUILTIN_EXPANSIONS:
                for syn in BUILTIN_EXPANSIONS[tl]:
                    if syn not in core and syn not in expanded:
                        expanded.append(syn)
            if " " in t and "-" not in t:
                hyph = t.replace(" ", "-")
                if hyph not in core and hyph not in expanded:
                    expanded.append(hyph)
            elif "-" in t:
                spaced = t.replace("-", " ")
                if spaced not in core and spaced not in expanded:
                    expanded.append(spaced)
        all_terms = core + expanded
        gen_c = "(" + " OR ".join(f'"{x}"' for x in all_terms) + ")"
        pub_c = "(" + " OR ".join(f'"{x}"[Title/Abstract]' for x in all_terms) + ")"
        epmc_c = "(" + " OR ".join(f'(TITLE:"{x}" OR ABSTRACT:"{x}")' for x in all_terms) + ")"
        general_clauses.append(gen_c)
        pubmed_clauses.append(pub_c)
        epmc_clauses.append(epmc_c)
        matrix.append({
            "facet_id": f["facet_id"],
            "label": f["label"],
            "core_terms": core,
            "expanded_synonyms": expanded,
            "all_terms": all_terms,
            "boolean_clause": gen_c,
        })

    return {
        "facet_synonym_matrix": matrix,
        "recommended_boolean_query": " AND ".join(general_clauses),
        "multi_db_boolean_queries": {
            "general_boolean": " AND ".join(general_clauses),
            "pubmed_mesh_tiab": " AND ".join(pubmed_clauses),
            "europepmc_title_abs": " AND ".join(epmc_clauses),
        },
    }


def analyze_directory(input_dir: Path) -> dict[str, Any]:
    if not input_dir.exists():
        return {"planner_version": PLANNER_VERSION, "case_id": "", "dedup_summary": {"raw_hits_count": 0, "unique_candidates_count": 0, "duplicates_merged_count": 0}, "ranked_candidates": [], "uncertainties": [{"issue_type": "missing_input_dir", "description": f"Input dir missing: {input_dir}"}]}

    case_path = input_dir / "case.json"
    case_data: dict[str, Any] = {}
    if case_path.exists():
        try:
            loaded = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError:
            case_data = {}
    task_path = input_dir / "task.md"
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    case_id = str(case_data.get("case_id") or "")
    facets = parse_facets(case_data, task_text)
    matrix_bundle = build_facet_synonym_matrix(facets)

    raw_hits: list[dict[str, Any]] = []
    query_gaps: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    executed_rounds: list[dict[str, Any]] = []

    if not case_path.exists():
        uncertainties.append({"issue_type": "missing_case_json", "description": "case.json absent; operated via flexible input discovery.", "manual_review_target": "input_dir"})

    rounds = case_data.get("search_rounds") or case_data.get("query_rounds") or []
    for r_idx, rnd in enumerate(rounds):
        if not isinstance(rnd, dict):
            continue
        rid = str(rnd.get("round_id") or f"R{r_idx+1}")
        sdb = str(rnd.get("source_db") or "unknown_db")
        qstr = str(rnd.get("query_string") or "")
        sfield = str(rnd.get("search_field") or "unspecified")
        results = rnd.get("results") or []
        executed_rounds.append({"round_id": rid, "source_db": sdb, "search_field": sfield, "query_string": qstr, "hit_count": len(results)})

        if rnd.get("error") or rnd.get("status") == "error" or rnd.get("status_code") in (429, 500, 502, 503, 504):
            query_gaps.append({"round_id": rid, "gap_type": "api_or_rate_limit_error", "detail": str(rnd.get("error") or rnd.get("status_code"))})
            uncertainties.append({"issue_type": "query_round_error", "description": f"Round {rid} ({sdb}) reported error/rate limit.", "manual_review_target": f"round:{rid}"})
        elif len(results) == 0:
            query_gaps.append({"round_id": rid, "gap_type": "empty_result", "detail": f"Query '{qstr}' on {sdb} ({sfield}) returned 0 hits."})
            uncertainties.append({"issue_type": "empty_search_round", "description": f"Round {rid} ({sdb}) returned 0 hits.", "manual_review_target": f"round:{rid}"})

        if sfield.lower() in ("title", "title_only"):
            query_gaps.append({"round_id": rid, "gap_type": "narrow_field_restriction", "detail": f"Round {rid} restricted to '{sfield}'; recommend expanding to title_abstract_keywords."})

        for h_idx, item in enumerate(results):
            if isinstance(item, dict):
                raw_hits.append(normalize_hit(item, len(raw_hits) + 1, sdb, rid, "query_round", f"search_rounds[{r_idx}].results[{h_idx}]"))

    for i_idx, imp in enumerate(case_data.get("incremental_import_states", []) or []):
        if isinstance(imp, dict):
            imp_id = str(imp.get("state_id") or f"IMP{i_idx+1}")
            sdb = str(imp.get("source_db") or "organizer_local_import")
            for h_idx, item in enumerate(imp.get("records", []) or []):
                if isinstance(item, dict):
                    raw_hits.append(normalize_hit(item, len(raw_hits) + 1, sdb, imp_id, "organizer_local_import", f"incremental_import_states[{i_idx}].records[{h_idx}]"))

    for k in ("candidates", "records", "results", "documents", "papers"):
        val = case_data.get(k)
        if isinstance(val, list):
            for h_idx, item in enumerate(val):
                if isinstance(item, dict):
                    raw_hits.append(normalize_hit(item, len(raw_hits) + 1, str(item.get("source_db") or "case_json"), "CASE", "query_round", f"{k}[{h_idx}]"))

    pdf_files: list[dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        if suf == ".json":
            try:
                pay = json.loads(p.read_text(encoding="utf-8"))
                recs, errs = extract_records_from_payload(pay)
                ch = "organizer_local_import" if "import" in rel.lower() else "query_round"
                for h_idx, item in enumerate(recs):
                    raw_hits.append(normalize_hit(item, len(raw_hits) + 1, rel, p.stem, ch, f"{rel}[{h_idx}]"))
                for e in errs:
                    query_gaps.append({"round_id": p.stem, "gap_type": "payload_error", "detail": str(e)})
            except (OSError, json.JSONDecodeError) as exc:
                uncertainties.append({"issue_type": "corrupt_json", "description": f"Failed to parse {rel}: {exc}", "manual_review_target": rel})
        elif suf in (".csv", ".tsv"):
            delim = "\t" if suf == ".tsv" else ","
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                for h_idx, row in enumerate(csv.DictReader(fh, delimiter=delim)):
                    raw_hits.append(normalize_hit(dict(row), len(raw_hits) + 1, rel, p.stem, "query_round", f"{rel}:row{h_idx+2}"))
        elif suf == ".pdf":
            pdf_files.append(extract_pdf_snippet(p))

    clusters: list[dict[str, Any]] = []
    metadata_conflicts: list[dict[str, Any]] = []
    duplicates_merged = 0

    for hit in raw_hits:
        matched_cluster = None
        match_tier = ""
        for cl in clusters:
            tier = match_candidates(hit, cl)
            if tier:
                matched_cluster = cl
                match_tier = tier
                break

        if matched_cluster is None:
            clusters.append({
                "canonical_key": hit["canonical_key"],
                "title": hit["title"],
                "norm_title": hit["norm_title"],
                "abstract": hit["abstract"],
                "keywords": hit["keywords"],
                "doi": hit["doi"],
                "pmid": hit["pmid"],
                "pmcid": hit["pmcid"],
                "arxiv_id": hit["arxiv_id"],
                "year": hit["year"],
                "first_author_surname": hit["first_author_surname"],
                "venue": hit["venue"],
                "source_provenance": [hit["provenance"]],
                "match_tiers": ["primary"],
            })
        else:
            duplicates_merged += 1
            matched_cluster["source_provenance"].append(hit["provenance"])
            matched_cluster["match_tiers"].append(match_tier)
            if not matched_cluster["abstract"] and hit["abstract"]:
                matched_cluster["abstract"] = hit["abstract"]
            if not matched_cluster["doi"] and hit["doi"]:
                matched_cluster["doi"] = hit["doi"]
            if matched_cluster["year"] and hit["year"] and matched_cluster["year"] != hit["year"]:
                metadata_conflicts.append({
                    "canonical_key": matched_cluster["canonical_key"],
                    "field": "year",
                    "values": [
                        {"source_db": matched_cluster["source_provenance"][0]["source_db"], "value": matched_cluster["year"]},
                        {"source_db": hit["provenance"]["source_db"], "value": hit["year"]},
                    ],
                })
                uncertainties.append({
                    "issue_type": "metadata_conflict",
                    "description": f"Year mismatch ({matched_cluster['year']} vs {hit['year']}) for {matched_cluster['canonical_key']}.",
                    "manual_review_target": f"canonical:{matched_cluster['canonical_key']}",
                })
            if matched_cluster["title"] and hit["title"] and title_jaccard(matched_cluster["title"], hit["title"]) < 0.75:
                metadata_conflicts.append({
                    "canonical_key": matched_cluster["canonical_key"],
                    "field": "title",
                    "values": [
                        {"source_db": matched_cluster["source_provenance"][0]["source_db"], "value": matched_cluster["title"]},
                        {"source_db": hit["provenance"]["source_db"], "value": hit["title"]},
                    ],
                })
                uncertainties.append({
                    "issue_type": "metadata_conflict",
                    "description": f"Divergent titles merged under {matched_cluster['canonical_key']}.",
                    "manual_review_target": f"canonical:{matched_cluster['canonical_key']}",
                })

    ranked: list[dict[str, Any]] = []
    facet_syn_map = {m["facet_id"]: m["all_terms"] for m in matrix_bundle["facet_synonym_matrix"]}
    for cl in clusters:
        haystack = f"{cl['title']} {cl['abstract']} {cl['keywords']}".lower()
        matched_f: list[str] = []
        missing_f: list[str] = []
        for f in facets:
            terms_to_check = facet_syn_map.get(f["facet_id"], f["terms"])
            if any(t.lower() in haystack for t in terms_to_check):
                matched_f.append(f["facet_id"])
            else:
                missing_f.append(f["facet_id"])
        score = round(len(matched_f) / len(facets), 4) if facets else 0.0
        id_comp = sum(1 for x in (cl["doi"], cl["pmid"], cl["pmcid"], cl["arxiv_id"]) if x)
        missing_fields = [fn for fn in ("doi", "year", "first_author_surname") if not cl[fn]]
        basis = (
            f"Matched facets {matched_f} in title/abstract/keywords (score={score})."
            if matched_f
            else "Retrieved in search/import payload; no explicit facet keyword matched in available title/abstract."
        )
        ranked.append({
            "canonical_key": cl["canonical_key"],
            "title": cl["title"],
            "doi": cl["doi"],
            "pmid": cl["pmid"],
            "year": cl["year"],
            "venue": cl["venue"],
            "facet_coverage_score": score,
            "matched_facets": matched_f,
            "missing_facets": missing_f,
            "identifier_completeness": id_comp,
            "missing_fields": missing_fields,
            "relevance_basis": basis,
            "source_provenance": cl["source_provenance"],
        })

    ranked.sort(key=lambda x: (-x["facet_coverage_score"], -x["identifier_completeness"], -(x["year"] or 0), x["canonical_key"]))
    for idx, item in enumerate(ranked, 1):
        item["rank"] = idx

    return {
        "planner_version": PLANNER_VERSION,
        "input_dir": str(input_dir),
        "case_id": case_id,
        "output_contract": case_data.get("output_contract", {}),
        "query_plan": {
            "research_facets": facets,
            "facet_synonym_matrix": matrix_bundle["facet_synonym_matrix"],
            "executed_rounds": executed_rounds,
            "recommended_boolean_query": matrix_bundle["recommended_boolean_query"],
            "multi_db_boolean_queries": matrix_bundle["multi_db_boolean_queries"],
        },
        "dedup_summary": {
            "raw_hits_count": len(raw_hits),
            "unique_candidates_count": len(ranked),
            "duplicates_merged_count": duplicates_merged,
        },
        "ranked_candidates": ranked,
        "metadata_conflicts": metadata_conflicts,
        "query_gaps": query_gaps,
        "uncertainties": uncertainties,
        "pdf_files": pdf_files,
        "boundary_disclosure": {
            "live_remote_coverage": "not_checked_offline",
            "incremental_import_separated": True,
        },
    }


def render_markdown(data: dict[str, Any]) -> str:
    ds = data["dedup_summary"]
    lines = [
        f"# Academic Literature Search Report (`{data['case_id'] or 'AUTO'}`)",
        "",
        f"- **Recommended Boolean Query**: `{data['query_plan']['recommended_boolean_query']}`",
        f"- **Hits**: raw={ds['raw_hits_count']}, unique={ds['unique_candidates_count']}, duplicates_merged={ds['duplicates_merged_count']}",
        f"- **Conflicts**: {len(data['metadata_conflicts'])} | **Query Gaps**: {len(data['query_gaps'])}",
        "",
        "## Facet Synonym Matrix",
    ]
    for m in data["query_plan"].get("facet_synonym_matrix", []):
        lines.append(f"- `{m['facet_id']}` ({m['label']}): `{m['boolean_clause']}`")
    lines.extend(["", "## Top Ranked Candidates"])
    for c in data["ranked_candidates"][:20]:
        lines.append(f"{c['rank']}. `{c['canonical_key']}` (score={c['facet_coverage_score']}) — {c['title']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Plan queries, deduplicate, and rank academic literature.")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    in_dir = resolve_input_dir(args.input_dir or None)
    out_p = Path(args.out) if args.out else resolve_default_out("work/search_analysis.json")

    res = analyze_directory(in_dir)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(f"Wrote search analysis (unique={res['dedup_summary']['unique_candidates_count']}) -> {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
