#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) systematic search, deduplication,
and screening auditor for challenge-5b90f5e9.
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
    return DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()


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
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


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


def normalize_record(raw: dict[str, Any], idx: int) -> dict[str, Any]:
    rid = str(raw.get("record_id") or raw.get("ref_id") or raw.get("id") or f"REC-{idx:03d}")
    title = raw.get("title") or ""
    if isinstance(title, list):
        title = str(title[0]) if title else ""
    title = str(title).strip()
    abstract = str(raw.get("abstract") or "").strip()
    return {
        "record_id": rid,
        "title": title,
        "norm_title": norm_title(title),
        "abstract": abstract,
        "doi": norm_doi(raw.get("doi") or raw.get("DOI")),
        "pmid": norm_id(raw.get("pmid") or raw.get("PMID")),
        "pmcid": norm_id(raw.get("pmcid") or raw.get("PMCID")),
        "arxiv_id": norm_id(raw.get("arxiv_id") or raw.get("arxiv")),
        "year": parse_year(raw.get("year") or raw.get("pub_year") or raw.get("published_year")),
        "first_author_surname": first_author_surname(raw.get("authors") or raw.get("author")),
        "source_db": str(raw.get("source_db") or raw.get("source") or "unspecified"),
        "is_preprint": bool(raw.get("is_preprint")) or ("preprint" in str(raw.get("pub_type") or "").lower()),
        "is_synthetic_fixture": bool(raw.get("is_synthetic_fixture") or raw.get("synthetic_fixture")),
        "reviewer_a": raw.get("reviewer_a"),
        "reviewer_b": raw.get("reviewer_b"),
    }


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    files_inventory: list[dict[str, Any]] = []
    raw_records: list[dict[str, Any]] = []
    reviewer_opinions: list[dict[str, Any]] = []
    pdf_previews: list[dict[str, Any]] = []

    for key in ("records", "papers", "exports", "candidates", "documents"):
        if isinstance(case_data.get(key), list):
            raw_records.extend(x for x in case_data[key] if isinstance(x, dict))
    for key in ("reviewer_opinions", "dual_annotations", "conflicting_opinions"):
        if isinstance(case_data.get(key), list):
            reviewer_opinions.extend(x for x in case_data[key] if isinstance(x, dict))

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
                if isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
                    for item in obj["message"]["items"]:
                        if isinstance(item, dict):
                            raw_records.append({"source_db": "crossref_local", **item})
                elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
                    for item in obj["resultList"]["result"]:
                        if isinstance(item, dict):
                            raw_records.append({"source_db": "europepmc_local", **item})
                elif isinstance(obj.get("records"), list):
                    raw_records.extend(x for x in obj["records"] if isinstance(x, dict))
                if isinstance(obj.get("reviewer_opinions"), list):
                    reviewer_opinions.extend(x for x in obj["reviewer_opinions"] if isinstance(x, dict))
            elif isinstance(obj, list):
                raw_records.extend(x for x in obj if isinstance(x, dict))
        elif ext in (".csv", ".tsv"):
            raw_records.extend(load_tabular(p))
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_preview(p))

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "criteria_version": str(case_data.get("criteria_version") or "v1.0"),
        "criteria": case_data.get("criteria", {}),
        "search_queries": case_data.get("search_queries") or case_data.get("queries") or [],
        "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory,
        "raw_records": raw_records,
        "reviewer_opinions": reviewer_opinions,
        "pdf_previews": pdf_previews,
    }


def analyze(input_dir: Path, title_threshold: float = 0.88, id_collision_floor: float = 0.55) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    recs = [normalize_record(r, i) for i, r in enumerate(inv["raw_records"], start=1)]
    uncertainties: list[dict[str, Any]] = []
    dedup_log: list[dict[str, Any]] = []
    deduplicated: list[dict[str, Any]] = []

    seen_by_id: dict[tuple[str, str], dict[str, Any]] = {}

    for rec in recs:
        merged_into: dict[str, Any] | None = None
        merge_basis = ""
        for k in ("doi", "pmid", "pmcid", "arxiv_id"):
            val = rec.get(k, "")
            if val and (k, val) in seen_by_id:
                cand = seen_by_id[(k, val)]
                if rec["norm_title"] and cand["norm_title"] and title_jaccard(rec["norm_title"], cand["norm_title"]) < id_collision_floor:
                    uncertainties.append({
                        "issue_type": "identifier_conflict",
                        "record_id": rec["record_id"],
                        "description": f"Shared {k}={val} with {cand['record_id']} but title similarity below {id_collision_floor}; kept separate.",
                        "manual_review_target": f"record:{rec['record_id']} vs {cand['record_id']}",
                    })
                else:
                    merged_into = cand
                    merge_basis = f"exact_{k}:{val}"
                break

        if not merged_into and rec["norm_title"]:
            for cand in deduplicated:
                sim = title_jaccard(rec["norm_title"], cand["norm_title"])
                if sim >= title_threshold:
                    a_ok = not rec["first_author_surname"] or not cand["first_author_surname"] or rec["first_author_surname"] == cand["first_author_surname"]
                    y_ok = rec["year"] is None or cand["year"] is None or abs(rec["year"] - cand["year"]) <= 1
                    if a_ok and y_ok:
                        merged_into = cand
                        merge_basis = f"title_author_year_match:sim={sim:.2f}"
                        if rec["is_preprint"] != cand["is_preprint"]:
                            merge_basis += ":preprint_journal_pair"
                        break

        if merged_into:
            dedup_log.append({
                "kept_record_id": merged_into["record_id"],
                "merged_record_id": rec["record_id"],
                "merge_basis": merge_basis,
                "source_db": rec["source_db"],
                "is_synthetic_fixture": rec["is_synthetic_fixture"],
            })
            continue

        for k in ("doi", "pmid", "pmcid", "arxiv_id"):
            if rec.get(k):
                seen_by_id[(k, rec[k])] = rec
        if not rec["abstract"]:
            uncertainties.append({
                "issue_type": "missing_abstract",
                "record_id": rec["record_id"],
                "description": f"Record {rec['record_id']} has empty abstract; escalate to uncertain_needs_human_review unless clearly out-of-scope by title.",
                "manual_review_target": f"record:{rec['record_id']}",
            })
        deduplicated.append(rec)

    # Index reviewer opinions by record_id
    op_map: dict[str, dict[str, Any]] = {}
    for op in inv["reviewer_opinions"]:
        rid = str(op.get("record_id") or "")
        if rid:
            op_map[rid] = op

    conflicts: list[dict[str, Any]] = []
    for rec in deduplicated:
        ra = rec.get("reviewer_a") or op_map.get(rec["record_id"], {}).get("reviewer_a")
        rb = rec.get("reviewer_b") or op_map.get(rec["record_id"], {}).get("reviewer_b")
        if isinstance(ra, dict) and isinstance(rb, dict):
            da = str(ra.get("decision") or "").lower()
            db = str(rb.get("decision") or "").lower()
            if da != db or ra.get("reason_code") != rb.get("reason_code"):
                ctype = "inclusion_vs_exclusion" if da != db else "reason_code_mismatch"
                conflicts.append({
                    "record_id": rec["record_id"],
                    "conflict_type": ctype,
                    "reviewer_a": ra,
                    "reviewer_b": rb,
                    "is_synthetic_fixture": bool(op_map.get(rec["record_id"], {}).get("is_synthetic_fixture") or rec["is_synthetic_fixture"]),
                })
                uncertainties.append({
                    "issue_type": "reviewer_conflict",
                    "record_id": rec["record_id"],
                    "description": f"Dual-reviewer disagreement ({ctype}) on {rec['record_id']}; requires explicit arbitration rationale.",
                    "manual_review_target": f"record:{rec['record_id']}",
                })

    prisma_counts = {
        "raw_record_count": len(recs),
        "duplicate_removed_count": len(dedup_log),
        "deduplicated_count": len(deduplicated),
    }

    return {
        "case_id": inv["case_id"],
        "output_contract": inv["output_contract"],
        "criteria_version": inv["criteria_version"],
        "criteria": inv["criteria"],
        "search_queries": inv["search_queries"],
        "boundary_declaration": {
            "mode": "finite_local_snapshot",
            "live_database_recall": "not_claimed_finite_snapshot",
            "human_review_fabricated": False,
        },
        "files_inventory": inv["files_inventory"],
        "pdf_previews": inv["pdf_previews"],
        "prisma_counts": prisma_counts,
        "deduplication_log": dedup_log,
        "deduplicated_records": deduplicated,
        "detected_conflicts": conflicts,
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    pc = report["prisma_counts"]
    lines = [
        f"# Systematic Screening Audit (`{report['case_id']}`)",
        "",
        f"- Criteria Version: `{report['criteria_version']}`",
        f"- Raw records: **{pc['raw_record_count']}** | Duplicates removed: **{pc['duplicate_removed_count']}** | Deduplicated pool: **{pc['deduplicated_count']}**",
        f"- Dual-reviewer conflicts detected: **{len(report['detected_conflicts'])}**",
        "",
        "## Deduplication Log",
    ]
    if not report["deduplication_log"]:
        lines.append("- None")
    else:
        for d in report["deduplication_log"]:
            lines.append(f"- Merged `{d['merged_record_id']}` into `{d['kept_record_id']}` ({d['merge_basis']})")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit systematic literature records, deduplication, and reviewer conflicts.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    parser.add_argument("--title-threshold", type=float, default=0.88)
    args = parser.parse_args()

    res = analyze(Path(args.input_dir), title_threshold=args.title_threshold)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md_out).write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "prisma_counts": res["prisma_counts"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
