#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) multi-database search normalizer,
deduplicator, conflict logger, and provenance merger for challenge-5c918ff0.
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

SOURCE_PRIORITY = {
    "publisher_local": 1,
    "crossref_local": 2,
    "europepmc_local": 3,
    "pubmed_local": 4,
    "openalex_local": 5,
    "organizer_local_import": 6,
    "csv_export": 7,
    "unspecified": 99,
}


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    return DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()


def norm_id(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val)).upper().strip()


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = NON_ALNUM_RE.sub(" ", str(val).lower())
    return WS_RE.sub(" ", s).strip()


def parse_year(val: Any) -> tuple[int | None, str]:
    if val is None or str(val).strip() == "":
        return None, "missing_in_source"
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    if not m:
        return None, "unknown_unparsed"
    return int(m.group(1)), "present"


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


def title_jaccard(t1: str, t2: str) -> float:
    s1 = set(norm_title(t1).split())
    s2 = set(norm_title(t2).split())
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def extract_pdf_preview(pdf_path: Path, max_chars: int = 1500) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    text = ""
    method = "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                text = proc.stdout[:max_chars]
                method = "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {"filename": pdf_path.name, "size_bytes": pdf_path.stat().st_size, "extraction_method": method, "preview": text.strip()}


def load_tabular(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh, delimiter=delim)]


def normalize_authors(raw_val: Any) -> tuple[list[str], str]:
    if raw_val is None or raw_val == "" or raw_val == []:
        return [], "missing_in_source"
    if isinstance(raw_val, list):
        out = []
        for a in raw_val:
            if isinstance(a, dict):
                nm = str(a.get("name") or f"{a.get('family', '')}, {a.get('given', '')}".strip(", ")).strip()
                if nm:
                    out.append(nm)
            elif str(a).strip():
                out.append(str(a).strip())
        return (out, "present") if out else ([], "unknown_unparsed")
    if isinstance(raw_val, str):
        parts = [x.strip() for x in re.split(r";|\band\b", raw_val) if x.strip()]
        return (parts, "present") if parts else ([], "unknown_unparsed")
    return [], "unknown_unparsed"


def normalize_source_record(raw: dict[str, Any], source_db: str, idx: int) -> dict[str, Any]:
    rid = str(raw.get("record_id") or raw.get("id") or f"{source_db}-{idx:03d}")
    title_raw = raw.get("title") or raw.get("paper_title") or raw.get("TI")
    if isinstance(title_raw, list):
        title_raw = title_raw[0] if title_raw else ""
    title = str(title_raw or "").strip()
    journal_raw = raw.get("journal") or raw.get("container-title") or raw.get("journalTitle") or raw.get("venue") or raw.get("JO")
    if isinstance(journal_raw, list):
        journal_raw = journal_raw[0] if journal_raw else ""
    journal = str(journal_raw or "").strip()
    year_val, year_status = parse_year(raw.get("year") or raw.get("pub_year") or raw.get("pubYear") or raw.get("published_year") or raw.get("PY"))
    authors_val, authors_status = normalize_authors(raw.get("authors") or raw.get("author") or raw.get("authorString") or raw.get("AU"))
    abstract = str(raw.get("abstract") or raw.get("abstractText") or raw.get("AB") or "").strip()
    pub_type = str(raw.get("publication_type") or raw.get("type") or raw.get("pubType") or "").strip()
    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    pmid = norm_id(raw.get("pmid") or raw.get("PMID"))
    pmcid = norm_id(raw.get("pmcid") or raw.get("PMCID"))
    arxiv_id = norm_id(raw.get("arxiv_id") or raw.get("arxiv"))

    field_status = {
        "doi": "present" if doi else "missing_in_source",
        "pmid": "present" if pmid else "missing_in_source",
        "pmcid": "present" if pmcid else "missing_in_source",
        "arxiv_id": "present" if arxiv_id else "missing_in_source",
        "title": "present" if title else "missing_in_source",
        "authors": authors_status,
        "journal": "present" if journal else "missing_in_source",
        "year": year_status,
        "publication_type": "present" if pub_type else "missing_in_source",
        "abstract": "present" if abstract else "missing_in_source",
    }
    return {
        "raw_record_id": rid,
        "source_db": source_db,
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "arxiv_id": arxiv_id,
        "title": title,
        "norm_title": norm_title(title),
        "authors": authors_val,
        "first_author_surname": first_author_surname(authors_val),
        "journal": journal,
        "year": year_val,
        "publication_type": pub_type,
        "abstract": abstract,
        "retracted_flag": bool(raw.get("retracted")) or ("retract" in str(raw.get("status") or "").lower()),
        "field_status": field_status,
    }


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    files_inventory: list[dict[str, Any]] = []
    source_batches: list[dict[str, Any]] = []
    import_states: list[dict[str, Any]] = []
    pdf_previews: list[dict[str, Any]] = []

    for key in ("database_responses", "sources", "source_results"):
        if isinstance(case_data.get(key), list):
            source_batches.extend(x for x in case_data[key] if isinstance(x, dict))
    for key in ("incremental_import_states", "import_states"):
        if isinstance(case_data.get(key), list):
            import_states.extend(x for x in case_data[key] if isinstance(x, dict))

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
            if isinstance(obj, dict):
                if "import" in p.name.lower() or "incremental_import_state" in obj:
                    import_states.append({"source_db": obj.get("source_db") or "organizer_local_import", "records": obj.get("records") or obj.get("results") or []})
                elif isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
                    source_batches.append({"source_db": "crossref_local", "query_string": obj["message"].get("query", {}).get("search-terms", ""), "degradation_status": "offline_snapshot_only", "records": obj["message"]["items"]})
                elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
                    source_batches.append({"source_db": "europepmc_local", "query_string": obj.get("request", {}).get("queryString", ""), "degradation_status": "offline_snapshot_only", "records": obj["resultList"]["result"]})
                elif isinstance(obj.get("records"), list) or isinstance(obj.get("results"), list):
                    source_batches.append({"source_db": obj.get("source_db") or p.stem, "query_string": obj.get("query_string") or "", "degradation_status": obj.get("degradation_status") or "offline_snapshot_only", "records": obj.get("records") or obj.get("results") or []})
        elif ext in (".csv", ".tsv"):
            source_batches.append({"source_db": p.stem or "csv_export", "query_string": "", "degradation_status": "offline_snapshot_only", "records": load_tabular(p)})
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_preview(p))

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory,
        "source_batches": source_batches,
        "import_states": import_states,
        "pdf_previews": pdf_previews,
    }


def analyze(input_dir: Path, title_threshold: float = 0.86, id_collision_floor: float = 0.55) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    uncertainties: list[dict[str, Any]] = []
    source_execution_log: list[dict[str, Any]] = []
    all_records: list[dict[str, Any]] = []

    for b_idx, batch in enumerate(inv["source_batches"], start=1):
        sdb = str(batch.get("source_db") or f"source_{b_idx}")
        dstatus = str(batch.get("degradation_status") or "ok")
        recs = batch.get("records") or batch.get("results") or []
        source_execution_log.append({
            "source_db": sdb,
            "query_string": str(batch.get("query_string") or ""),
            "degradation_status": dstatus,
            "raw_hit_count": len(recs),
            "is_incremental_import": False,
        })
        if dstatus in ("rate_limited", "unavailable", "schema_changed", "partial_timeout"):
            uncertainties.append({
                "issue_type": "source_degradation",
                "source_db": sdb,
                "description": f"Database {sdb} reported degradation_status={dstatus}; coverage from this source is incomplete.",
                "manual_review_target": f"source:{sdb}",
            })
        for r_idx, raw in enumerate(recs, start=1):
            if isinstance(raw, dict):
                all_records.append(normalize_source_record(raw, sdb, r_idx))

    for imp_idx, imp in enumerate(inv["import_states"], start=1):
        sdb = str(imp.get("source_db") or f"organizer_local_import_{imp_idx}")
        recs = imp.get("records") or imp.get("results") or []
        source_execution_log.append({
            "source_db": sdb,
            "query_string": "[LOCAL_INCREMENTAL_IMPORT]",
            "degradation_status": "offline_snapshot_only",
            "raw_hit_count": len(recs),
            "is_incremental_import": True,
        })
        for r_idx, raw in enumerate(recs, start=1):
            if isinstance(raw, dict):
                all_records.append(normalize_source_record(raw, sdb, r_idx))

    merged_records: list[dict[str, Any]] = []
    field_conflicts: list[dict[str, Any]] = []
    seen_id: dict[tuple[str, str], dict[str, Any]] = {}
    duplicates_merged = 0

    for rec in all_records:
        target: dict[str, Any] | None = None
        match_basis = ""
        for k in ("doi", "pmid", "pmcid", "arxiv_id"):
            val = rec.get(k, "")
            if val and (k, val) in seen_id:
                cand = seen_id[(k, val)]
                if rec["norm_title"] and cand["norm_title"] and title_jaccard(rec["norm_title"], cand["norm_title"]) < id_collision_floor:
                    uncertainties.append({
                        "issue_type": "identifier_conflict",
                        "record_id": rec["raw_record_id"],
                        "description": f"ID collision on {k}={val} between {rec['source_db']}:{rec['raw_record_id']} and {cand['canonical_id']}; kept separate.",
                        "manual_review_target": f"record:{rec['raw_record_id']}",
                    })
                else:
                    target = cand
                    match_basis = f"exact_{k}:{val}"
                break

        if not target and rec["norm_title"]:
            for cand in merged_records:
                sim = title_jaccard(rec["norm_title"], cand["norm_title"])
                if sim >= title_threshold:
                    a_ok = not rec["first_author_surname"] or not cand["first_author_surname"] or rec["first_author_surname"] == cand["first_author_surname"]
                    y_ok = rec["year"] is None or cand["year"] is None or abs(rec["year"] - cand["year"]) <= 1
                    if a_ok and y_ok:
                        target = cand
                        match_basis = f"fuzzy_title_author_year:sim={sim:.2f}"
                        break

        if target is None:
            cid = f"CAN-{len(merged_records) + 1:03d}"
            fp = {f: rec["source_db"] for f, st in rec["field_status"].items() if st == "present"}
            merged_obj = {
                "canonical_id": cid,
                "source_dbs": [rec["source_db"]],
                "raw_record_ids": [f"{rec['source_db']}:{rec['raw_record_id']}"],
                "merge_bases": [],
                "doi": rec["doi"],
                "pmid": rec["pmid"],
                "pmcid": rec["pmcid"],
                "arxiv_id": rec["arxiv_id"],
                "title": rec["title"],
                "norm_title": rec["norm_title"],
                "authors": rec["authors"],
                "first_author_surname": rec["first_author_surname"],
                "journal": rec["journal"],
                "year": rec["year"],
                "publication_type": rec["publication_type"],
                "abstract": rec["abstract"],
                "retracted_flag": rec["retracted_flag"],
                "field_provenance": fp,
                "field_status": dict(rec["field_status"]),
            }
            merged_records.append(merged_obj)
            for k in ("doi", "pmid", "pmcid", "arxiv_id"):
                if rec.get(k):
                    seen_id[(k, rec[k])] = merged_obj
        else:
            duplicates_merged += 1
            if rec["source_db"] not in target["source_dbs"]:
                target["source_dbs"].append(rec["source_db"])
            target["raw_record_ids"].append(f"{rec['source_db']}:{rec['raw_record_id']}")
            target["merge_bases"].append(match_basis)
            if rec["retracted_flag"]:
                target["retracted_flag"] = True

            # Deterministic field conflict detection & precedence merge
            for f in ("title", "journal", "year", "publication_type", "abstract", "doi", "pmid", "pmcid", "arxiv_id"):
                new_val = rec.get(f)
                old_val = target.get(f)
                if new_val and not old_val:
                    target[f] = new_val
                    target["field_provenance"][f] = rec["source_db"]
                    target["field_status"][f] = "present"
                elif new_val and old_val and str(new_val).strip().lower() != str(old_val).strip().lower():
                    old_src = target["field_provenance"].get(f, "unspecified")
                    new_prio = SOURCE_PRIORITY.get(rec["source_db"], 50)
                    old_prio = SOURCE_PRIORITY.get(old_src, 50)
                    winner = rec["source_db"] if new_prio < old_prio else old_src
                    if winner == rec["source_db"]:
                        target[f] = new_val
                        target["field_provenance"][f] = rec["source_db"]
                    field_conflicts.append({
                        "canonical_id": target["canonical_id"],
                        "field": f,
                        "values": {old_src: old_val, rec["source_db"]: new_val},
                        "winning_source": winner,
                    })
                    uncertainties.append({
                        "issue_type": "cross_db_field_conflict",
                        "canonical_id": target["canonical_id"],
                        "description": f"Field '{f}' differs between {old_src} ({old_val}) and {rec['source_db']} ({new_val}); kept {winner}.",
                        "manual_review_target": f"record:{target['canonical_id']}:{f}",
                    })

    # Per-DB coverage summary
    db_stats: dict[str, dict[str, int]] = {}
    for entry in source_execution_log:
        db_stats.setdefault(entry["source_db"], {"raw_hits": 0, "unique_only_hits": 0, "shared_hits": 0})
        db_stats[entry["source_db"]]["raw_hits"] += entry["raw_hit_count"]
    for m in merged_records:
        m.pop("norm_title", None)
        m.pop("first_author_surname", None)
        if len(m["source_dbs"]) == 1:
            sdb = m["source_dbs"][0]
            db_stats.setdefault(sdb, {"raw_hits": 0, "unique_only_hits": 0, "shared_hits": 0})
            db_stats[sdb]["unique_only_hits"] += 1
        else:
            for sdb in m["source_dbs"]:
                db_stats.setdefault(sdb, {"raw_hits": 0, "unique_only_hits": 0, "shared_hits": 0})
                db_stats[sdb]["shared_hits"] += 1

    source_coverage_summary = [{"source_db": k, **v} for k, v in db_stats.items()]

    merge_summary = {
        "raw_total_records": len(all_records),
        "duplicates_merged_count": duplicates_merged,
        "merged_unique_records": len(merged_records),
    }

    return {
        "case_id": inv["case_id"],
        "output_contract": inv["output_contract"],
        "boundary_declaration": {
            "mode": "local_source_bound",
            "live_remote_coverage": "not_checked_offline",
            "global_novelty_claim": False,
        },
        "files_inventory": inv["files_inventory"],
        "pdf_previews": inv["pdf_previews"],
        "merge_summary": merge_summary,
        "source_execution_log": source_execution_log,
        "source_coverage_summary": source_coverage_summary,
        "merged_records": merged_records,
        "field_conflicts": field_conflicts,
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    ms = report["merge_summary"]
    lines = [
        f"# Multi-Database Federated Merge (`{report['case_id']}`)",
        "",
        f"- Raw records across sources: **{ms['raw_total_records']}** | Merged duplicates: **{ms['duplicates_merged_count']}** | Unique records: **{ms['merged_unique_records']}**",
        f"- Field conflicts detected: **{len(report['field_conflicts'])}**",
        "",
        "## Source Coverage Summary",
        "| Source DB | Raw Hits | Unique-Only Hits | Shared Hits |",
        "| --- | ---: | ---: | ---: |",
    ]
    for s in report["source_coverage_summary"]:
        lines.append(f"| {s['source_db']} | {s['raw_hits']} | {s['unique_only_hits']} | {s['shared_hits']} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize, deduplicate, and merge multi-database search payloads.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    parser.add_argument("--title-threshold", type=float, default=0.86)
    args = parser.parse_args()

    res = analyze(Path(args.input_dir), title_threshold=args.title_threshold)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md_out).write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "merge_summary": res["merge_summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
