#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research frontier & temporal trend analyzer
for challenge-073af7d3.

Deduplicates multi-source records, tracks publication date-stage provenance
(published_print / online_first / preprint / unknown_year), computes exact
annual counts, topic shares, YoY growth rates, and flags small-sample (<5) noise.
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


def analyze_trends(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    raw_records: list[dict[str, Any]] = extract_records(case_data, "case.json")
    file_hashes: dict[str, str] = {}

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        file_hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        if rel in ("case.json", "task.md"):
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
        sig = "small_sample_fluctuation" if cnt < 5 else "steady_plateau"
        temporal_trends.append({
            "year": yr,
            "record_count": cnt,
            "topic_shares": topic_shares,
            "yoy_growth_rate": yoy,
            "signal_classification": sig,
        })
        prev_cnt = cnt

    return {
        "case_id": case_data.get("case_id", ""),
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
        "deduplicated_records": unique,
    }


def render_markdown(ana: dict[str, Any]) -> str:
    cs = ana["corpus_summary"]
    lines = [
        f"# Research Frontier & Trend Analysis — `{ana.get('case_id', 'UNKNOWN')}`",
        "",
        f"- Raw: {cs['raw_record_count']} | Duplicates Removed: {cs['duplicates_removed']} | Deduplicated: {cs['deduplicated_record_count']} | Unknown Year: {cs['unknown_year_count']}",
        f"- Date Stage Breakdown: `{json.dumps(cs['date_stage_breakdown'], ensure_ascii=False)}`",
        "",
    ]
    for row in ana["temporal_trends"]:
        lines.append(f"- {row['year']}: count={row['record_count']}, yoy={row['yoy_growth_rate']}, signal={row['signal_classification']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze temporal research trends & topic counts.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    ana = analyze_trends(Path(args.input_dir))
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(ana, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(ana), encoding="utf-8")
    print(json.dumps({"case_id": ana["case_id"], "deduplicated": ana["corpus_summary"]["deduplicated_record_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
