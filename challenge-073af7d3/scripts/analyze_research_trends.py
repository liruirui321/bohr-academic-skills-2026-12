#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research frontier, inflection point,
volume-bias-adjusted velocity/CAGR, bursting-keyword, co-occurrence cluster,
terminology-drift, and emerging-gap detector for challenge-073af7d3 (V2.1).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}
DOI_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
WS_RE = re.compile(r"\s+")
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "into",
    "is", "it", "of", "on", "or", "study", "that", "the", "this", "to", "under",
    "using", "via", "with", "over", "based", "analysis", "approach", "method",
    "methods", "model", "models", "note", "survey", "evaluation",
}
NEG_STUDY_RE = re.compile(r"\b(fail\w*|negative result\w*|null\b|mode collapse|degrad\w*|instab\w*|limitation\w*)\b", re.I)
BENCHMARK_RE = re.compile(r"\b(benchmark\w*|dataset\w*|corpus|evaluation suite)\b", re.I)


def norm_doi(val: Any) -> str:
    return DOI_RE.sub("", str(val or "").strip()).lower().strip()


def norm_title(val: Any) -> str:
    return WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", str(val or "").lower())).strip()


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 2 and t not in STOPWORDS and not t.isdigit()]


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
    rid = str(raw.get("record_id") or raw.get("ref_id") or raw.get("id") or f"REC-{idx:03d}").strip()
    title = str(raw.get("title") or raw.get("paper_title") or "").strip()
    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    pmid = str(raw.get("pmid") or raw.get("PMID") or "").strip()
    year = parse_year(raw.get("year") or raw.get("pub_year") or raw.get("published_year"))
    venue = str(raw.get("venue") or raw.get("journal") or raw.get("source") or "").strip()
    stage = str(raw.get("date_stage") or "").strip().lower()
    if stage not in ("published_print", "online_first", "preprint", "unknown_year"):
        if year is None:
            stage = "unknown_year"
        elif "preprint" in venue.lower() or "arxiv" in venue.lower() or raw.get("arxiv_id"):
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
        "venue": venue,
        "date_stage": stage,
        "topics": [str(t) for t in topics],
        "methods": [str(m) for m in methods],
        "abstract": str(raw.get("abstract") or "").strip()[:500],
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


def parse_ris(text: str, source_file: str, start_idx: int) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {"keywords": []}
    has_data = False
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            if has_data:
                records.append(normalize_record(cur, start_idx + len(records), source_file))
            cur = {"keywords": []}
            has_data = False
            continue
        has_data = True
        if tag == "ID" and not cur.get("id"):
            cur["id"] = val
        elif tag in ("TI", "T1") and not cur.get("title"):
            cur["title"] = val
        elif tag in ("PY", "Y1") and not cur.get("year"):
            cur["year"] = val
        elif tag in ("KW",):
            cur["keywords"].append(val)
        elif tag in ("DO", "DOI"):
            cur["doi"] = val
        elif tag in ("AB", "N2"):
            cur["abstract"] = val
        elif tag in ("JO", "JF", "T2"):
            cur["venue"] = val
    if has_data:
        records.append(normalize_record(cur, start_idx + len(records), source_file))
    return records


def _detect_terminology_drift(
    unique: list[dict[str, Any]],
    topic_early: Counter[str],
    topic_recent: Counter[str],
    early_total: int,
    recent_total: int,
) -> list[dict[str, Any]]:
    topic_methods: dict[str, set[str]] = defaultdict(set)
    topic_tokens: dict[str, set[str]] = defaultdict(set)
    for r in unique:
        ctx_toks = set(_tokens(f"{r.get('title', '')} {r.get('abstract', '')}"))
        for t in r["topics"]:
            t_toks = set(_tokens(t.replace("_", " ")))
            topic_methods[t].update(m.lower() for m in r.get("methods", []) if m)
            topic_tokens[t].update(ctx_toks - t_toks)

    declining_terms = []
    rising_terms = []
    for t in set(topic_early) | set(topic_recent):
        se = topic_early[t] / early_total if early_total else 0.0
        sr = topic_recent[t] / recent_total if recent_total else 0.0
        if topic_early[t] > 0 and (topic_recent[t] == 0 or (sr - se) <= -0.10):
            declining_terms.append(t)
        if topic_recent[t] > 0 and (topic_early[t] == 0 or (sr - se) >= 0.10):
            rising_terms.append(t)

    pairs: list[dict[str, Any]] = []
    for t_old in declining_terms:
        for t_new in rising_terms:
            if t_old == t_new:
                continue
            m1, m2 = topic_methods[t_old], topic_methods[t_new]
            m_jacc = (len(m1 & m2) / len(m1 | m2)) if (m1 and m2) else 0.0
            k1, k2 = topic_tokens[t_old], topic_tokens[t_new]
            k_jacc = (len(k1 & k2) / len(k1 | k2)) if (k1 and k2) else 0.0
            conf = round(0.55 * m_jacc + 0.45 * k_jacc, 4)
            if m_jacc >= 0.45 or k_jacc >= 0.25 or conf >= 0.35:
                pairs.append({
                    "older_term": t_old,
                    "newer_term": t_new,
                    "method_jaccard": round(m_jacc, 4),
                    "context_token_jaccard": round(k_jacc, 4),
                    "drift_confidence": conf,
                    "shared_methods": sorted(m1 & m2)[:5],
                })
    pairs.sort(key=lambda x: x["drift_confidence"], reverse=True)
    return pairs


def compute_frontier_and_gaps(unique: list[dict[str, Any]], date_stage_counts: Counter[str]) -> dict[str, Any]:
    dated = [r for r in unique if r["year"] is not None]
    years = sorted({r["year"] for r in dated if r["year"] is not None})
    if len(years) >= 2:
        mid_idx = max(1, len(years) // 2)
        early_years = set(years[:mid_idx])
        recent_years = set(years[mid_idx:])
    else:
        early_years = set()
        recent_years = set(years)

    early_total = sum(1 for r in dated if r["year"] in early_years)
    recent_total = sum(1 for r in dated if r["year"] in recent_years)
    early_span = max(1, len(early_years))
    recent_span = max(1, len(recent_years))
    early_mid = (sum(early_years) / len(early_years)) if early_years else (min(years) if years else 2020)
    recent_mid = (sum(recent_years) / len(recent_years)) if recent_years else (max(years) if years else 2025)
    dt = max(1.0, recent_mid - early_mid)

    topic_early: Counter[str] = Counter()
    topic_recent: Counter[str] = Counter()
    topic_total: Counter[str] = Counter()
    method_counts: Counter[str] = Counter()
    topic_method_pairs: Counter[tuple[str, str]] = Counter()
    topic_cooccur: Counter[tuple[str, str]] = Counter()

    tok_early: Counter[str] = Counter()
    tok_recent: Counter[str] = Counter()
    total_tok_early = 0
    total_tok_recent = 0

    for r in unique:
        r_toks = _tokens(f"{r.get('title', '')} {r.get('abstract', '')}")
        r_bigrams = [f"{r_toks[i]} {r_toks[i + 1]}" for i in range(len(r_toks) - 1)]
        r_terms = set(r_toks) | set(r_bigrams)
        if r["year"] in early_years:
            tok_early.update(r_terms)
            total_tok_early += 1
        elif r["year"] in recent_years:
            tok_recent.update(r_terms)
            total_tok_recent += 1

        r_topics = list(dict.fromkeys(r["topics"]))
        for idx_t, t in enumerate(r_topics):
            topic_total[t] += 1
            if r["year"] in early_years:
                topic_early[t] += 1
            elif r["year"] in recent_years:
                topic_recent[t] += 1
            for m in r["methods"]:
                method_counts[m] += 1
                topic_method_pairs[(t, m)] += 1
            for t2 in r_topics[idx_t + 1 :]:
                a, b = sorted((t, t2))
                topic_cooccur[(a, b)] += 1

    drift_pairs = _detect_terminology_drift(unique, topic_early, topic_recent, early_total, recent_total)
    drift_topics = {d["older_term"] for d in drift_pairs} | {d["newer_term"] for d in drift_pairs}

    frontier_topics: list[dict[str, Any]] = []
    for t, total in topic_total.most_common():
        ec, rc = topic_early[t], topic_recent[t]
        rec_share = round(rc / total, 4) if total else 0.0
        share_early = round(ec / early_total, 4) if early_total else 0.0
        share_recent = round(rc / recent_total, 4) if recent_total else 0.0
        share_delta = round(share_recent - share_early, 4)

        # Volume-adjusted emergence velocity & smoothed CAGR
        vol_vel = round(((share_recent + 0.01) / (share_early + 0.01)) - 1.0, 4) if early_total else round(share_recent * 10.0, 4)
        rate_early = (ec / early_span) + 0.25
        rate_recent = (rc / recent_span) + 0.25
        cagr = round((rate_recent / rate_early) ** (1.0 / dt) - 1.0, 4)

        # Lifecycle & evolution_signal (volume-bias guarded)
        if t in drift_topics:
            ev_type = "terminology_drift"
            lifecycle = "terminology_drift"
        elif ec == 0 and rc > 0 and early_total > 0:
            ev_type = "emerging"
            lifecycle = "emerging"
        elif share_delta >= 0.06 and cagr > 0.05:
            ev_type = "growing"
            lifecycle = "accelerating"
        elif share_delta <= -0.06 or (ec > 0 and rc == 0):
            ev_type = "declining"
            lifecycle = "declining"
        elif total >= 4 and abs(share_delta) < 0.06:
            ev_type = "growing" if share_delta >= 0 else "declining"
            lifecycle = "mature_plateau"
        else:
            ev_type = "growing" if share_delta >= 0 else "declining"
            lifecycle = "accelerating" if share_delta > 0 else "mature_plateau"

        frontier_topics.append({
            "topic": t,
            "total_count": total,
            "early_count": ec,
            "recent_count": rc,
            "share_early": share_early,
            "share_recent": share_recent,
            "share_delta": share_delta,
            "cagr": cagr,
            "volume_adjusted_velocity": vol_vel,
            "recent_concentration": rec_share,
            "lifecycle_stage": lifecycle,
            "evolution_signal": ev_type,
        })

    # Bursting keywords (recent vs early relative frequency)
    bursting_keywords: list[dict[str, Any]] = []
    for term, rc_tok in tok_recent.most_common():
        if rc_tok < 2:
            continue
        ec_tok = tok_early[term]
        f_early = ec_tok / max(1, total_tok_early)
        f_recent = rc_tok / max(1, total_tok_recent)
        b_score = round(((f_recent + 0.01) / (f_early + 0.01)) * math.log1p(rc_tok), 4)
        if f_recent > f_early:
            bursting_keywords.append({
                "term": term,
                "early_count": ec_tok,
                "recent_count": rc_tok,
                "freq_early": round(f_early, 4),
                "freq_recent": round(f_recent, 4),
                "burst_score": b_score,
            })
    bursting_keywords.sort(key=lambda x: x["burst_score"], reverse=True)

    # Co-occurrence clusters (topics + methods)
    cooccurrence_clusters: list[dict[str, Any]] = []
    for idx_c, (t, tot) in enumerate(topic_total.most_common(6), 1):
        assoc_methods = [m for (tp, m), cnt in topic_method_pairs.most_common() if tp == t and cnt > 0][:5]
        co_topics = [b if a == t else a for (a, b), cnt in topic_cooccur.most_common() if (a == t or b == t) and cnt > 0][:4]
        cooccurrence_clusters.append({
            "cluster_id": f"CL-{idx_c:02d}",
            "core_topics": [t] + co_topics,
            "associated_methods": assoc_methods,
            "record_count": tot,
            "early_count": topic_early[t],
            "recent_count": topic_recent[t],
        })

    # Multi-criteria representative selection (covering all 6 allowed criteria)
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
        txt = f"{r.get('title', '')} {r.get('abstract', '')}"
        if NEG_STUDY_RE.search(txt):
            criterion = "negative_or_failure_study"
        elif BENCHMARK_RE.search(txt) or "benchmark_suite" in r.get("methods", []):
            criterion = "benchmark_dataset"
        elif len(r["topics"]) >= 2:
            criterion = "high_centrality_bridge"
        elif recency >= 0.75:
            criterion = "recent_frontier_shift"
        elif (r["citation_count"] or 0) > 0:
            criterion = "foundational_method"
        else:
            criterion = "regime_boundary_case"
        score = round(0.35 * recency + 0.35 * min(1.0, cit_vel / 40.0) + 0.30 * min(1.0, centrality), 4)
        rep_scores.append({
            "record_id": r["record_id"],
            "title": r["title"],
            "year": r["year"],
            "composite_score": score,
            "selection_criterion": criterion,
        })
    rep_scores.sort(key=lambda x: x["composite_score"], reverse=True)

    # Ensure diversity across criteria when available
    picked: list[dict[str, Any]] = []
    seen_crit: set[str] = set()
    for crit in ("foundational_method", "recent_frontier_shift", "negative_or_failure_study", "benchmark_dataset", "high_centrality_bridge"):
        match = next((x for x in rep_scores if x["selection_criterion"] == crit), None)
        if match and match not in picked:
            picked.append(match)
            seen_crit.add(crit)
    for item in rep_scores:
        if len(picked) >= 10:
            break
        if item not in picked:
            picked.append(item)

    # Emerging gap sparsity matrix
    top_topics = [t for t, _ in topic_total.most_common(6)]
    top_methods = [m for m, _ in method_counts.most_common(6)]
    gap_cells: list[dict[str, Any]] = []
    for t in top_topics:
        for m in top_methods:
            if topic_method_pairs[(t, m)] == 0:
                gap_cells.append({
                    "topic": t,
                    "method_or_dimension": m,
                    "observed_count": 0,
                    "search_scope_checked": f"Local bounded corpus ({len(unique)} deduplicated records, {min_year}-{max_year})",
                })

    # Explicit caveats on finite snapshot coverage / survivorship / venue bias
    venue_counts = Counter(r["venue"] for r in unique if r.get("venue"))
    top_venues = venue_counts.most_common(3)
    top3_share = round(sum(c for _, c in top_venues) / max(1, len(unique)), 4) if venue_counts else 0.0
    neg_count = sum(1 for x in rep_scores if x["selection_criterion"] == "negative_or_failure_study")
    bias_caveats = {
        "finite_snapshot_coverage": f"Bounded local snapshot of {len(unique)} record(s) across {min_year}-{max_year}; recent-year edge counts may lag due to online_first/indexing delay.",
        "survivorship_bias": f"Indexed corpus may under-represent null/negative outcomes ({neg_count} explicit negative/failure study/studies detected).",
        "venue_and_indexing_bias": f"Top-3 venue concentration={top3_share:.2f} ({[v for v, _ in top_venues]}); preprints={date_stage_counts.get('preprint', 0)}.",
    }

    return {
        "frontier_topics": frontier_topics,
        "terminology_drift_pairs": drift_pairs,
        "bursting_keywords": bursting_keywords[:12],
        "cooccurrence_clusters": cooccurrence_clusters,
        "representative_candidates": picked[:10],
        "emerging_gap_matrix": gap_cells[:12],
        "bias_and_coverage_caveats": bias_caveats,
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
            elif suf == ".jsonl":
                for i, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if ln.strip():
                        try:
                            raw_records.append(normalize_record(json.loads(ln), len(raw_records) + i, rel))
                        except json.JSONDecodeError:
                            pass
            elif suf in (".csv", ".tsv"):
                delim = "\t" if suf == ".tsv" else ","
                with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                    for i, row in enumerate(csv.DictReader(fh, delimiter=delim), 1):
                        raw_records.append(normalize_record(dict(row), len(raw_records) + i, rel))
            elif suf == ".bib":
                raw_records.extend(parse_bibtex(p.read_text(encoding="utf-8", errors="replace"), rel, len(raw_records) + 1))
            elif suf == ".ris":
                raw_records.extend(parse_ris(p.read_text(encoding="utf-8", errors="replace"), rel, len(raw_records) + 1))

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
    multi_year = len(by_year) >= 2
    for yr in sorted(by_year.keys()):
        recs = by_year[yr]
        cnt = len(recs)
        topic_cnt: Counter[str] = Counter()
        for r in recs:
            for t in r["topics"]:
                topic_cnt[t] += 1
        topic_shares = {t: round(c / cnt, 4) for t, c in sorted(topic_cnt.items())}
        yoy = round((cnt - prev_cnt) / prev_cnt, 4) if (prev_cnt and prev_cnt > 0) else None
        if not multi_year:
            sig = "insufficient_span"
        elif cnt < 5:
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

    frontier_diag = compute_frontier_and_gaps(unique, date_stage_counts)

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
    parser = argparse.ArgumentParser(description="Analyze temporal research trends, inflections, & emerging gaps (V2.1).")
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
