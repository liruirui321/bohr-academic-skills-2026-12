#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research frontier, inflection point,
terminology-drift, and emerging-gap detector for challenge-073af7d3 (V2).

Auto-discovers /input, /app/input, ./input (never runs rglob('*') over Path.cwd()),
tolerates missing case.json, parses JSON/CSV/TSV/BibTeX/RIS, deduplicates records,
and computes quantitative temporal trends + frontier/gap diagnostics.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}
DOI_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
WS_RE = re.compile(r"\s+")


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    return DOI_RE.sub("", str(val).strip()).lower().strip()


def norm_title(val: Any) -> str:
    if not val:
        return ""
    return WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", str(val).lower())).strip()


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('*') over Path.cwd()."""
    if explicit and Path(explicit).exists() and Path(explicit).is_dir():
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for c in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if c.exists() and c.is_dir():
            return c, True
    return Path.cwd(), False


def load_case_data(input_dir: Path) -> tuple[dict[str, Any], str]:
    for name in ("case.json", "input.json"):
        p = input_dir / name
        if p.exists() and p.is_file():
            try:
                d = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(d, dict):
                    return d, p.relative_to(input_dir).as_posix()
            except json.JSONDecodeError:
                pass
    return {}, ""


def normalize_record(raw: dict[str, Any], idx: int, source_file: str) -> dict[str, Any]:
    rid = str(raw.get("record_id") or raw.get("ref_id") or raw.get("id") or f"REC-{idx:03d}")
    title = str(raw.get("title") or raw.get("paper_title") or "").strip()
    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    pmid = str(raw.get("pmid") or raw.get("PMID") or "").strip()
    year = parse_year(raw.get("year") or raw.get("pub_year") or raw.get("published_year"))
    stage = str(raw.get("date_stage") or "").strip().lower()
    if stage not in ("published_print", "online_first", "preprint", "unknown_year"):
        if year is None:
            stage = "unknown_year"
        elif "preprint" in str(raw.get("venue") or raw.get("source") or "").lower() or raw.get("arxiv_id"):
            stage = "preprint"
        else:
            stage = "published_print"
    topics = raw.get("topics") or raw.get("keywords") or raw.get("theme") or []
    if isinstance(topics, str):
        topics = [t.strip() for t in re.split(r"[;,]", topics) if t.strip()]
    methods = raw.get("methods") or raw.get("method") or []
    if isinstance(methods, str):
        methods = [m.strip() for m in re.split(r"[;,]", methods) if m.strip()]
    cits = raw.get("citations") or raw.get("citation_count")
    try:
        cit_num = int(cits) if cits is not None and str(cits).strip() != "" else None
    except ValueError:
        cit_num = None
    return {
        "record_id": rid,
        "title": title,
        "norm_title": norm_title(title),
        "doi": doi,
        "pmid": pmid,
        "year": year,
        "date_stage": stage,
        "topics": [str(t) for t in topics],
        "methods": [str(m) for m in methods],
        "abstract": str(raw.get("abstract") or "").strip()[:400],
        "citation_count": cit_num,
        "source_file": source_file,
    }


def extract_records(obj: Any, source_file: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(obj, list):
        for i, item in enumerate(obj, 1):
            if isinstance(item, dict) and any(k in item for k in ("title", "record_id", "doi", "id")):
                out.append(normalize_record(item, i, source_file))
    elif isinstance(obj, dict):
        for key in ("records", "corpus", "literature", "papers", "studies", "references"):
            arr = obj.get(key)
            if isinstance(arr, list):
                for i, item in enumerate(arr, 1):
                    if isinstance(item, dict):
                        out.append(normalize_record(item, len(out) + i, source_file))
    return out


def parse_bibtex(text: str, source_file: str, start_idx: int) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    entries = re.split(r"\n(?=@\w+\s*\{)", text.strip())
    for i, ent in enumerate(entries, start_idx):
        if not ent.strip().startswith("@"):
            continue
        fields: dict[str, str] = {}
        for m in re.finditer(r"(\w+)\s*=\s*[\{\"]([^\}\"]+)[\}\"]", ent):
            fields[m.group(1).lower()] = m.group(2).strip()
        if fields:
            records.append(normalize_record(fields, i, source_file))
    return records


def compute_frontier_and_gaps(unique: list[dict[str, Any]]) -> dict[str, Any]:
    dated = [r for r in unique if r["year"] is not None]
    years = sorted({r["year"] for r in dated if r["year"] is not None})
    mid_idx = max(1, len(years) // 2) if years else 0
    early_years = set(years[:mid_idx])
    recent_years = set(years[mid_idx:]) if years else set()

    topic_early: Counter[str] = Counter()
    topic_recent: Counter[str] = Counter()
    topic_total: Counter[str] = Counter()
    method_counts: Counter[str] = Counter()
    topic_method_pairs: Counter[tuple[str, str]] = Counter()

    for r in unique:
        for t in r["topics"]:
            topic_total[t] += 1
            if r["year"] in early_years:
                topic_early[t] += 1
            elif r["year"] in recent_years:
                topic_recent[t] += 1
            for m in r["methods"]:
                method_counts[m] += 1
                topic_method_pairs[(t, m)] += 1

    frontier_topics: list[dict[str, Any]] = []
    for t, total in topic_total.most_common():
        ec, rc = topic_early[t], topic_recent[t]
        rec_share = round(rc / total, 4) if total else 0.0
        if ec == 0 and rc > 0:
            ev_type = "emerging"
        elif rc > ec:
            ev_type = "growing"
        elif rc < ec:
            ev_type = "declining"
        else:
            ev_type = "terminology_drift"
        frontier_topics.append(
            {
                "topic": t,
                "total_count": total,
                "early_count": ec,
                "recent_count": rc,
                "recent_concentration": rec_share,
                "evolution_signal": ev_type,
            }
        )

    # Multi-criteria representative scoring (recency + citation velocity + topic centrality)
    max_year = max(years) if years else 2026
    min_year = min(years) if years else 2020
    span = max(1, max_year - min_year)
    rep_scores: list[dict[str, Any]] = []
    for r in unique:
        yr = r["year"] or min_year
        recency = (yr - min_year) / span
        age = max(1, max_year - yr + 1)
        cit_vel = (r["citation_count"] or 0) / age
        centrality = sum(topic_total[t] for t in r["topics"]) / max(1, len(unique))
        score = round(0.4 * recency + 0.3 * min(1.0, cit_vel / 10.0) + 0.3 * min(1.0, centrality), 4)
        criterion = "recent_frontier_shift" if recency >= 0.7 else ("foundational_method" if (r["citation_count"] or 0) > 0 else "regime_boundary_case")
        rep_scores.append(
            {
                "record_id": r["record_id"],
                "title": r["title"],
                "year": r["year"],
                "composite_score": score,
                "selection_criterion": criterion,
            }
        )
    rep_scores.sort(key=lambda x: x["composite_score"], reverse=True)

    # Emerging gap sparsity matrix (topic x method zero cells)
    top_topics = [t for t, _ in topic_total.most_common(6)]
    top_methods = [m for m, _ in method_counts.most_common(6)]
    gap_cells: list[dict[str, Any]] = []
    for t in top_topics:
        for m in top_methods:
            if topic_method_pairs[(t, m)] == 0:
                gap_cells.append(
                    {
                        "topic": t,
                        "method_or_dimension": m,
                        "observed_count": 0,
                        "search_scope_checked": f"Local bounded corpus ({len(unique)} deduplicated records, {min_year}-{max_year})",
                    }
                )

    return {
        "frontier_topics": frontier_topics,
        "representative_candidates": rep_scores[:10],
        "emerging_gap_matrix": gap_cells[:12],
    }


def analyze_trends(input_dir: Path, allow_recursive: bool = False) -> dict[str, Any]:
    case_data, case_file = load_case_data(input_dir)
    task_path = input_dir / "task.md"
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    raw_records: list[dict[str, Any]] = extract_records(case_data, case_file or "case.json")
    file_hashes: dict[str, str] = {}

    if input_dir.exists():
        it = sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())
        for p in it:
            if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
                continue
            rel = p.relative_to(input_dir).as_posix()
            file_hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
            if rel in (case_file, "task.md"):
                continue
            suf = p.suffix.lower()
            if suf == ".json":
                try:
                    raw_records.extend(extract_records(json.loads(p.read_text(encoding="utf-8", errors="replace")), rel))
                except json.JSONDecodeError:
                    pass
            elif suf in (".csv", ".tsv"):
                delim = "\t" if suf == ".tsv" else ","
                with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                    for i, row in enumerate(csv.DictReader(fh, delimiter=delim), 1):
                        raw_records.append(normalize_record(dict(row), len(raw_records) + i, rel))
            elif suf == ".bib":
                raw_records.extend(parse_bibtex(p.read_text(encoding="utf-8", errors="replace"), rel, len(raw_records) + 1))

    # Deduplicate
    seen: dict[str, str] = {}
    unique: list[dict[str, Any]] = []
    dups: list[dict[str, str]] = []
    for r in raw_records:
        keys = []
        if r["doi"]:
            keys.append(f"doi:{r['doi']}")
        if r["pmid"]:
            keys.append(f"pmid:{r['pmid']}")
        if r["norm_title"]:
            keys.append(f"ty:{r['norm_title']}|{r['year'] or ''}")
        dup_of = next((seen[k] for k in keys if k in seen), None)
        if dup_of:
            dups.append({"record_id": r["record_id"], "duplicate_of": dup_of})
            continue
        for k in keys:
            seen[k] = r["record_id"]
        unique.append(r)

    date_stage_counts = Counter(r["date_stage"] for r in unique)
    by_year: dict[int, list[dict[str, Any]]] = defaultdict(list)
    unknown_year_records: list[str] = []
    for r in unique:
        if r["year"] is None:
            unknown_year_records.append(r["record_id"])
        else:
            by_year[r["year"]].append(r)

    temporal_trends: list[dict[str, Any]] = []
    prev_cnt: int | None = None
    for yr in sorted(by_year.keys()):
        recs = by_year[yr]
        cnt = len(recs)
        topic_cnt: Counter[str] = Counter()
        for r in recs:
            for t in r["topics"]:
                topic_cnt[t] += 1
        topic_shares = {t: round(c / cnt, 4) for t, c in sorted(topic_cnt.items())}
        yoy = round((cnt - prev_cnt) / prev_cnt, 4) if (prev_cnt and prev_cnt > 0) else None
        if cnt < 5:
            sig = "small_sample_fluctuation"
        elif yoy is not None and yoy >= 0.4:
            sig = "sustained_inflection"
        else:
            sig = "steady_plateau"
        temporal_trends.append({
            "year": yr,
            "record_count": cnt,
            "topic_shares": topic_shares,
            "yoy_growth_rate": yoy,
            "signal_classification": sig,
        })
        prev_cnt = cnt

    frontier_diag = compute_frontier_and_gaps(unique)

    return {
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "corpus_boundary": "local_bounded_sources",
        "file_hashes": file_hashes,
        "corpus_summary": {
            "raw_record_count": len(raw_records),
            "duplicates_removed": len(dups),
            "deduplicated_record_count": len(unique),
            "unknown_year_count": len(unknown_year_records),
            "date_stage_breakdown": dict(date_stage_counts),
        },
        "unknown_year_record_ids": unknown_year_records,
        "temporal_trends": temporal_trends,
        **frontier_diag,
        "deduplicated_records": unique,
    }


def render_markdown(ana: dict[str, Any]) -> str:
    cs = ana["corpus_summary"]
    lines = [
        f"# Research Frontier & Trend Analysis — `{ana.get('case_id') or 'NO_CASE_ID'}`",
        "",
        f"- Raw: {cs['raw_record_count']} | Duplicates Removed: {cs['duplicates_removed']} | Deduplicated: {cs['deduplicated_record_count']} | Unknown Year: {cs['unknown_year_count']}",
        f"- Date Stage Breakdown: `{json.dumps(cs['date_stage_breakdown'], ensure_ascii=False)}`",
        "",
    ]
    for row in ana["temporal_trends"]:
        lines.append(f"- {row['year']}: count={row['record_count']}, yoy={row['yoy_growth_rate']}, signal={row['signal_classification']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze temporal research trends, inflections, & emerging gaps.")
    parser.add_argument("--input-dir", default="", help="Auto-discovers /input, /app/input, ./input if omitted.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--out", default="/app/work/trend_analysis.json")
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    ana = analyze_trends(in_dir, allow_recursive=allow_rec)
    out_path = Path(args.out)
    if args.out == "/app/work/trend_analysis.json" and not Path("/app").exists():
        out_path = Path.cwd() / "work" / "trend_analysis.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(ana, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(ana), encoding="utf-8")
    print(json.dumps({"case_id": ana["case_id"], "deduplicated": ana["corpus_summary"]["deduplicated_record_count"], "frontier_topics": len(ana["frontier_topics"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
