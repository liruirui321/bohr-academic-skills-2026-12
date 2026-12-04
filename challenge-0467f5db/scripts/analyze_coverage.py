#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) search coverage & omission analyzer
for challenge-0467f5db.

Inventories /input (case.json, task.md, Crossref/EuropePMC/publisher JSONs,
reference graphs, query rounds, incremental import states, CSV/BibTeX/PDFs),
freezes and deduplicates the known-reference denominator, aligns retrieval rounds
by identifier and title-author-year keys, detects empty synonym-spinning, and
emits coverage_analysis.json + coverage_report.md under /app/work.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
WS_RE = re.compile(r"\s+")


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    s = str(val).strip()
    s = DOI_PREFIX_RE.sub("", s)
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
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def title_jaccard(t1: str, t2: str) -> float:
    s1 = set(norm_title(t1).split())
    s2 = set(norm_title(t2).split())
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def extract_record_fields(raw: dict[str, Any], idx: int, default_prefix: str = "REF") -> dict[str, Any]:
    rid = str(
        raw.get("ref_id")
        or raw.get("id")
        or raw.get("record_id")
        or raw.get("uid")
        or f"{default_prefix}-{idx:03d}"
    )
    title = str(
        raw.get("title")
        or (raw.get("title")[0] if isinstance(raw.get("title"), list) and raw.get("title") else "")
        or raw.get("paper_title")
        or ""
    ).strip()
    if isinstance(raw.get("title"), list):
        title = str(raw["title"][0]) if raw["title"] else ""
    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    pmid = norm_id(raw.get("pmid") or raw.get("PMID"))
    pmcid = norm_id(raw.get("pmcid") or raw.get("PMCID"))
    arxiv_id = norm_id(raw.get("arxiv_id") or raw.get("arxiv"))
    year = parse_year(
        raw.get("year")
        or raw.get("pub_year")
        or raw.get("published_year")
        or raw.get("issued")
    )
    surname = first_author_surname(raw.get("authors") or raw.get("author") or raw.get("first_author"))
    status_flag = str(raw.get("record_status") or raw.get("status") or "").lower()
    retracted = bool(raw.get("retracted")) or ("retract" in status_flag) or ("withdraw" in status_flag)
    unavailable = bool(raw.get("unavailable_fulltext")) or ("unavailable" in status_flag)
    return {
        "ref_id": rid,
        "title": title,
        "norm_title": norm_title(title),
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "arxiv_id": arxiv_id,
        "year": year,
        "first_author_surname": surname,
        "retracted": retracted,
        "unavailable_fulltext": unavailable,
        "source": str(raw.get("source") or raw.get("source_db") or raw.get("venue") or ""),
        "raw": raw,
    }


def load_tabular_records(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh, delimiter=delim)
        for row in reader:
            rows.append(dict(row))
    return rows


def extract_pdf_snippet(pdf_path: Path, max_chars: int = 1500) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    text = ""
    method = "none"
    if pdftotext:
        try:
            proc = subprocess.run(
                [pdftotext, str(pdf_path), "-"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0:
                text = proc.stdout[:max_chars]
                method = "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {
        "filename": pdf_path.name,
        "size_bytes": pdf_path.stat().st_size,
        "extraction_method": method,
        "preview": text.strip(),
    }


def match_candidate(cand: dict[str, Any], ref: dict[str, Any], threshold: float = 0.85) -> tuple[str | None, str | None]:
    # Check Tier 1 & 2 exact identifiers first
    for id_key, tier in (("doi", "exact_doi"), ("pmid", "exact_pmid"), ("pmcid", "exact_pmcid"), ("arxiv_id", "exact_arxiv")):
        cv = cand.get(id_key, "")
        rv = ref.get(id_key, "")
        if cv and rv and cv == rv:
            # Verify against identifier conflict if both have titles
            if cand.get("norm_title") and ref.get("norm_title"):
                sim = title_jaccard(cand["norm_title"], ref["norm_title"])
                if sim < 0.55:
                    return None, f"identifier_conflict:{id_key}={cv}:title_sim={sim:.2f}"
            return tier, None

    # Tier 3: title + author + year fallback
    if cand.get("norm_title") and ref.get("norm_title"):
        sim = title_jaccard(cand["norm_title"], ref["norm_title"])
        if sim >= threshold:
            cy, ry = cand.get("year"), ref.get("year")
            ca, ra = cand.get("first_author_surname"), ref.get("first_author_surname")
            author_ok = (not ca or not ra or ca == ra)
            year_ok = (cy is None or ry is None or abs(cy - ry) <= 1)
            if author_ok and year_ok:
                note = "year_drift_warning" if (cy and ry and cy != ry) else None
                return "title_author_year_match", note
    return None, None


def freeze_reference_set(raw_refs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    frozen: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    seen_ids: dict[tuple[str, str], str] = {}
    seen_titles: dict[str, str] = {}
    dup_count = 0
    retracted_unavail = 0

    for idx, raw in enumerate(raw_refs, start=1):
        rec = extract_record_fields(raw, idx, "REF")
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
    }
    return frozen, summary, uncertainties


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    files_inventory: list[dict[str, Any]] = []
    raw_refs: list[dict[str, Any]] = []
    query_rounds: list[dict[str, Any]] = []
    import_states: list[dict[str, Any]] = []
    pdf_previews: list[dict[str, Any]] = []

    # Pull inline structures from case.json if supplied
    for key in ("reference_set", "known_references", "gold_references", "references"):
        if isinstance(case_data.get(key), list):
            raw_refs.extend(case_data[key])
    for key in ("search_rounds", "query_rounds", "queries", "retrieval_rounds"):
        if isinstance(case_data.get(key), list):
            query_rounds.extend(case_data[key])
    for key in ("incremental_import_states", "import_states"):
        if isinstance(case_data.get(key), list):
            import_states.extend(case_data[key])

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size, "ext": p.suffix.lower()})
        if rel in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            lname = p.name.lower()
            if isinstance(obj, dict):
                if "reference" in lname and isinstance(obj.get("records"), list):
                    raw_refs.extend(obj["records"])
                elif "reference_set" in obj and isinstance(obj["reference_set"], list):
                    raw_refs.extend(obj["reference_set"])
                if "import" in lname or "incremental_import_state" in obj:
                    import_states.append({"file": rel, **obj})
                if "results" in obj and isinstance(obj["results"], list):
                    query_rounds.append({
                        "round_id": obj.get("round_id") or p.stem,
                        "round_type": obj.get("round_type") or "initial_query",
                        "query_string": obj.get("query_string") or obj.get("query") or "",
                        "source_db": obj.get("source_db") or obj.get("source") or p.stem,
                        "search_field": obj.get("search_field") or "unspecified",
                        "time_window": obj.get("time_window") or "unspecified",
                        "results": obj["results"],
                    })
                elif "message" in obj and isinstance(obj["message"], dict) and isinstance(obj["message"].get("items"), list):
                    # Crossref API payload shape
                    query_rounds.append({
                        "round_id": p.stem,
                        "round_type": "initial_query",
                        "query_string": obj["message"].get("query", {}).get("search-terms", ""),
                        "source_db": "crossref_local_snapshot",
                        "search_field": "crossref_metadata",
                        "time_window": "unspecified",
                        "results": obj["message"]["items"],
                    })
                elif "resultList" in obj and isinstance(obj["resultList"], dict) and isinstance(obj["resultList"].get("result"), list):
                    # EuropePMC API payload shape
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
                if "ref" in lname or "gold" in lname or "seed" in lname:
                    raw_refs.extend([x for x in obj if isinstance(x, dict)])
                else:
                    query_rounds.append({
                        "round_id": p.stem,
                        "round_type": "initial_query",
                        "query_string": "",
                        "source_db": p.stem,
                        "results": [x for x in obj if isinstance(x, dict)],
                    })
        elif ext in (".csv", ".tsv"):
            rows = load_tabular_records(p)
            if "ref" in p.name.lower() or "gold" in p.name.lower() or "seed" in p.name.lower():
                raw_refs.extend(rows)
            else:
                query_rounds.append({
                    "round_id": p.stem,
                    "round_type": "initial_query",
                    "query_string": "",
                    "source_db": p.stem,
                    "results": rows,
                })
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_snippet(p))

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory,
        "raw_refs": raw_refs,
        "query_rounds": query_rounds,
        "import_states": import_states,
        "pdf_previews": pdf_previews,
        "case_data": case_data,
    }


def analyze(input_dir: Path, title_threshold: float = 0.85) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    frozen_refs, ref_summary, ref_uncertainties = freeze_reference_set(inv["raw_refs"])
    uncertainties: list[dict[str, Any]] = list(ref_uncertainties)

    # Track per-reference coverage across rounds
    covered_by: dict[str, dict[str, Any]] = {}
    round_progression: list[dict[str, Any]] = []

    all_rounds = list(inv["query_rounds"])
    for ist in inv["import_states"]:
        if isinstance(ist.get("records"), list) or isinstance(ist.get("results"), list):
            all_rounds.append({
                "round_id": str(ist.get("state_id") or ist.get("file") or "import_state"),
                "round_type": "incremental_import",
                "query_string": "[LOCAL_INCREMENTAL_IMPORT]",
                "source_db": str(ist.get("source_db") or "organizer_local_import"),
                "results": ist.get("records") or ist.get("results") or [],
            })

    for r_idx, rnd in enumerate(all_rounds, start=1):
        rid = str(rnd.get("round_id") or f"R{r_idx}")
        rtype = str(rnd.get("round_type") or ("initial_query" if r_idx == 1 else "supplemental_query"))
        if rtype not in ("initial_query", "supplemental_query", "incremental_import"):
            rtype = "supplemental_query"
        results = rnd.get("results") or []

        new_hits = 0
        dup_hits = 0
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
                    if ref["ref_id"] not in covered_by:
                        covered_by[ref["ref_id"]] = {
                            "first_round_id": rid,
                            "round_type": rtype,
                            "match_tier": tier,
                            "note": note,
                            "candidate_id": cand["ref_id"],
                        }
                        new_hits += 1
                    else:
                        dup_hits += 1
                    break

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
            "source_db": str(rnd.get("source_db") or ""),
            "search_field": str(rnd.get("search_field") or ""),
            "time_window": str(rnd.get("time_window") or ""),
            "raw_result_count": len(results),
            "new_unique_hits": new_hits,
            "duplicate_hits": dup_hits,
            "cumulative_covered": len(covered_by),
            "is_empty_spin": is_spin,
            "reported_omission_decreased": new_hits > 0,
        })

    elig = ref_summary["eligible_reference_count"]
    cov_n = len(covered_by)
    omit_n = elig - cov_n
    cov_rate = round(cov_n / elig, 6) if elig > 0 else 0.0
    omit_rate = round(omit_n / elig, 6) if elig > 0 else 0.0

    item_matrix: list[dict[str, Any]] = []
    omitted_items: list[dict[str, Any]] = []
    for ref in frozen_refs:
        hit = covered_by.get(ref["ref_id"])
        if hit:
            item_matrix.append({
                "ref_id": ref["ref_id"],
                "title": ref["title"],
                "doi": ref["doi"],
                "year": ref["year"],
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
                "status": "omitted",
                "first_round_id": None,
                "match_tier": "unmatched",
            })
            # Suggest deterministic preliminary category based on available clues
            cat = "other"
            if ref["retracted"] or ref["unavailable_fulltext"]:
                cat = "retracted_or_unavailable"
            elif not (ref["doi"] or ref["pmid"] or ref["pmcid"] or ref["arxiv_id"]):
                cat = "identifier_anomaly_or_conflict"
            omitted_items.append({
                "ref_id": ref["ref_id"],
                "title": ref["title"],
                "preliminary_category": cat,
                "year": ref["year"],
                "source_hint": ref["source"],
            })

    return {
        "case_id": inv["case_id"],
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
        },
        "round_progression": round_progression,
        "frozen_references": [{k: v for k, v in r.items() if k != "raw"} for r in frozen_refs],
        "item_status_matrix": item_matrix,
        "omitted_candidates": omitted_items,
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    m = report["coverage_metrics"]
    rs = report["reference_set_summary"]
    lines = [
        f"# Coverage & Omission Analysis (`{report['case_id']}`)",
        "",
        f"- Raw reference count: **{rs['raw_reference_count']}** | Eligible denominator: **{rs['eligible_reference_count']}** | Duplicates removed: **{rs['duplicate_count']}**",
        f"- Covered: **{m['covered_count']}** ({m['coverage_rate']*100:.2f}%) | Omitted: **{m['omitted_count']}** ({m['omission_rate']*100:.2f}%)",
        f"- Boundary: `{report['local_boundary']['mode']}` (`live_remote_coverage={report['local_boundary']['live_remote_coverage']}`)",
        "",
        "## Round Progression",
        "| Round ID | Type | Source | New Unique Hits | Duplicate Hits | Cumulative Covered | Empty Spin? |",
        "| --- | --- | --- | ---: | ---: | ---: | --- |",
    ]
    for r in report["round_progression"]:
        lines.append(
            f"| {r['round_id']} | {r['round_type']} | {r['source_db']} | {r['new_unique_hits']} | {r['duplicate_hits']} | {r['cumulative_covered']} | {r['is_empty_spin']} |"
        )
    lines.extend(["", "## Omitted Reference Items"])
    if not report["omitted_candidates"]:
        lines.append("- None")
    else:
        for o in report["omitted_candidates"]:
            lines.append(f"- `{o['ref_id']}` ({o['year']}): {o['title']} [preliminary={o['preliminary_category']}]")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze search coverage and omissions from local sources.")
    parser.add_argument("--input-dir", required=True, help="Directory containing case.json, task.md, and source files")
    parser.add_argument("--out", required=True, help="Output JSON path")
    parser.add_argument("--md-out", default="", help="Optional Markdown summary output path")
    parser.add_argument("--title-threshold", type=float, default=0.85, help="Title Jaccard similarity threshold")
    args = parser.parse_args()

    res = analyze(Path(args.input_dir), title_threshold=args.title_threshold)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "coverage_metrics": res["coverage_metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
