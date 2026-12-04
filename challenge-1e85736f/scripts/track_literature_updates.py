#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) incremental literature discovery & tracking
analyzer for challenge-1e85736f.

Inventories /input (case.json, task.md, Crossref/EuropePMC/publisher payloads,
prior snapshots, current batches, incremental_import_states, PDFs), normalizes
identifiers and version chains, separates true new discoveries from version
upgrades, retractions, delayed-ingest backfills, stale noise, and cross-source
duplicates, and emits deterministic tracking_analysis.json + tracking_report.md.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
ARXIV_VER_RE = re.compile(r"^(?:arxiv:)?(.+?)(v\d+)$", re.I)
ARXIV_PREFIX_RE = re.compile(r"^arxiv:", re.I)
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


def parse_arxiv(val: Any) -> tuple[str, str]:
    if not val:
        return "", ""
    s = ARXIV_PREFIX_RE.sub("", str(val).strip())
    m = ARXIV_VER_RE.match(s)
    if m:
        return m.group(1).lower(), m.group(2).lower()
    return s.lower(), ""


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = str(val).lower()
    s = NON_ALNUM_RE.sub(" ", s)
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


def parse_date(val: Any) -> dt.date | None:
    if val is None:
        return None
    if isinstance(val, dict) and "date-parts" in val:
        parts = val.get("date-parts", [[]])[0]
        if parts:
            y = int(parts[0])
            m = int(parts[1]) if len(parts) > 1 else 1
            d = int(parts[2]) if len(parts) > 2 else 1
            try:
                return dt.date(y, m, d)
            except ValueError:
                return None
    s = str(val).strip()
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m_ym = re.search(r"\b(\d{4})-(\d{1,2})\b", s)
    if m_ym:
        try:
            return dt.date(int(m_ym.group(1)), int(m_ym.group(2)), 1)
        except ValueError:
            return None
    m_y = re.search(r"\b(19\d{2}|20\d{2})\b", s)
    if m_y:
        return dt.date(int(m_y.group(1)), 1, 1)
    return None


def parse_year(val: Any) -> int | None:
    d = parse_date(val)
    return d.year if d else None


def extract_record(raw: dict[str, Any], idx: int, default_channel: str = "query_feed") -> dict[str, Any]:
    rid = str(
        raw.get("record_id")
        or raw.get("ref_id")
        or raw.get("id")
        or raw.get("uid")
        or f"REC-{idx:03d}"
    )
    title_raw = raw.get("title") or raw.get("paper_title") or ""
    if isinstance(title_raw, list):
        title = str(title_raw[0]) if title_raw else ""
    else:
        title = str(title_raw).strip()

    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    pmid = norm_id(raw.get("pmid") or raw.get("PMID"))
    pmcid = norm_id(raw.get("pmcid") or raw.get("PMCID"))
    arxiv_base, arxiv_ver = parse_arxiv(raw.get("arxiv_id") or raw.get("arxiv"))
    if not arxiv_ver and raw.get("version"):
        v = str(raw.get("version")).strip().lower()
        if v:
            arxiv_ver = v

    pub_date = parse_date(
        raw.get("published_date")
        or raw.get("pub_date")
        or raw.get("published")
        or raw.get("issued")
        or raw.get("firstPublicationDate")
        or raw.get("year")
    )
    idx_date = parse_date(
        raw.get("indexed_date")
        or raw.get("created_date")
        or raw.get("deposited_date")
        or raw.get("created")
    )
    year = pub_date.year if pub_date else parse_year(raw.get("year"))
    surname = first_author_surname(raw.get("authors") or raw.get("author") or raw.get("authorString"))

    status_txt = str(raw.get("status") or raw.get("record_status") or raw.get("update_type") or "").lower()
    retracted = bool(raw.get("retracted")) or any(
        k in status_txt for k in ("retract", "withdraw", "errat", "corrigend")
    )
    venue = str(raw.get("journal") or raw.get("venue") or raw.get("container-title") or "")
    if isinstance(raw.get("container-title"), list):
        venue = str(raw["container-title"][0]) if raw["container-title"] else ""
    pub_stage = str(raw.get("publication_stage") or raw.get("stage") or "").lower()
    if not pub_stage:
        if doi and "arxiv" not in doi and venue and "arxiv" not in venue.lower():
            pub_stage = "published_journal"
        elif arxiv_base or "arxiv" in venue.lower() or "biorxiv" in venue.lower() or "medrxiv" in venue.lower():
            pub_stage = "preprint"
        else:
            pub_stage = "unknown"

    if doi:
        ckey = f"doi:{doi}"
    elif arxiv_base:
        ckey = f"arxiv:{arxiv_base}"
    elif pmid:
        ckey = f"pmid:{pmid}"
    elif pmcid:
        ckey = f"pmcid:{pmcid}"
    else:
        ckey = f"tay:{norm_title(title)}|{surname}|{year or 'unk'}"

    return {
        "record_id": rid,
        "canonical_key": ckey,
        "title": title,
        "norm_title": norm_title(title),
        "doi": doi,
        "arxiv_base": arxiv_base,
        "arxiv_ver": arxiv_ver,
        "pmid": pmid,
        "pmcid": pmcid,
        "first_author_surname": surname,
        "year": year,
        "published_date": pub_date.isoformat() if pub_date else None,
        "indexed_date": idx_date.isoformat() if idx_date else None,
        "venue": venue,
        "publication_stage": pub_stage,
        "retracted_or_erratum": retracted,
        "source_db": str(raw.get("source_db") or raw.get("source") or "local_snapshot"),
        "source_channel": str(raw.get("source_channel") or default_channel),
        "raw": raw,
    }


def extract_pdf_snippet(pdf_path: Path, max_chars: int = 1200) -> dict[str, Any]:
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
    return {"path": str(pdf_path), "size_bytes": pdf_path.stat().st_size, "method": method, "snippet": text}


def load_tabular(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh, delimiter=delim)]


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
    return records, errors


def same_paper(a: dict[str, Any], b: dict[str, Any], fuzzy_thresh: float = 0.88) -> tuple[bool, str]:
    if a["doi"] and b["doi"] and a["doi"] == b["doi"]:
        return True, "exact_doi"
    if a["arxiv_base"] and b["arxiv_base"] and a["arxiv_base"] == b["arxiv_base"]:
        return True, "exact_arxiv_base"
    if a["pmid"] and b["pmid"] and a["pmid"] == b["pmid"]:
        return True, "exact_pmid"
    if a["pmcid"] and b["pmcid"] and a["pmcid"] == b["pmcid"]:
        return True, "exact_pmcid"
    if a["norm_title"] and b["norm_title"]:
        if a["norm_title"] == b["norm_title"]:
            if not a["first_author_surname"] or not b["first_author_surname"] or a["first_author_surname"] == b["first_author_surname"]:
                return True, "exact_title_author"
        sim = title_jaccard(a["title"], b["title"])
        if sim >= fuzzy_thresh and a["first_author_surname"] and a["first_author_surname"] == b["first_author_surname"]:
            return True, "fuzzy_title_author"
    return False, ""


def make_idempotency_key(sub_id: str, win_id: str, ckey: str, uclass: str) -> str:
    raw = f"{sub_id}|{win_id}|{ckey}|{uclass}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def analyze_directory(input_dir: Path, lookback_grace_days: int = 2) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    case_id = str(case_data.get("case_id") or "UNKNOWN_CASE")

    sub_cfg = case_data.get("subscription") or case_data.get("subscription_config") or {}
    sub_id = str(sub_cfg.get("subscription_id") or case_data.get("subscription_id") or "SUB-DEFAULT")
    win_id = str(sub_cfg.get("window_id") or case_data.get("window_id") or "W-CURRENT")
    tz_name = str(sub_cfg.get("timezone") or case_data.get("timezone") or "UTC")
    win_start = parse_date(sub_cfg.get("window_start") or case_data.get("window_start"))
    win_end = parse_date(sub_cfg.get("window_end") or case_data.get("window_end"))
    grace = int(sub_cfg.get("lookback_grace_days", lookback_grace_days))

    prior_raw: list[dict[str, Any]] = []
    for k in ("prior_snapshot", "previous_snapshot", "baseline_records", "seen_items"):
        val = case_data.get(k)
        if isinstance(val, list):
            prior_raw.extend(x for x in val if isinstance(x, dict))
        elif isinstance(val, dict):
            r, _ = extract_records_from_payload(val)
            prior_raw.extend(r)

    current_raw: list[tuple[dict[str, Any], str]] = []
    retry_ledger: list[dict[str, Any]] = []
    for k in ("current_batch", "current_records", "candidates", "feed_results"):
        val = case_data.get(k)
        if isinstance(val, list):
            for x in val:
                if isinstance(x, dict):
                    if x.get("error") or x.get("status_code") in (429, 500, 502, 503, 504):
                        retry_ledger.append({"source": k, "detail": x})
                    else:
                        current_raw.append((x, "query_feed"))
        elif isinstance(val, dict):
            r, errs = extract_records_from_payload(val)
            for x in r:
                current_raw.append((x, "query_feed"))
            for e in errs:
                retry_ledger.append({"source": k, "detail": e})

    for rnd in case_data.get("search_rounds", []) or []:
        if isinstance(rnd, dict):
            if rnd.get("error") or rnd.get("status") == "error":
                retry_ledger.append({"source": rnd.get("round_id", "round"), "detail": rnd})
            for x in rnd.get("results", []) or []:
                if isinstance(x, dict):
                    x_copy = dict(x)
                    x_copy.setdefault("source_db", rnd.get("source_db", "search_round"))
                    current_raw.append((x_copy, "query_feed"))

    for imp in case_data.get("incremental_import_states", []) or []:
        if isinstance(imp, dict):
            for x in imp.get("records", []) or []:
                if isinstance(x, dict):
                    x_copy = dict(x)
                    x_copy.setdefault("source_db", imp.get("source_db", "organizer_local_import"))
                    current_raw.append((x_copy, "organizer_local_import"))

    inventory: dict[str, Any] = {"json_files": [], "csv_tsv_files": [], "pdf_files": []}
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        if suf == ".json":
            inventory["json_files"].append(rel)
            try:
                pay = json.loads(p.read_text(encoding="utf-8"))
                r, errs = extract_records_from_payload(pay)
                ch = "organizer_local_import" if "import" in rel.lower() else "query_feed"
                if "prior" in rel.lower() or "baseline" in rel.lower() or "snapshot_prev" in rel.lower():
                    prior_raw.extend(r)
                else:
                    for x in r:
                        current_raw.append((x, ch))
                    for e in errs:
                        retry_ledger.append({"source": rel, "detail": e})
            except (OSError, json.JSONDecodeError) as exc:
                retry_ledger.append({"source": rel, "detail": str(exc)})
        elif suf in (".csv", ".tsv"):
            inventory["csv_tsv_files"].append(rel)
            for row in load_tabular(p):
                current_raw.append((row, "query_feed"))
        elif suf == ".pdf":
            inventory["pdf_files"].append(extract_pdf_snippet(p))

    prior_items = [extract_record(r, i + 1, "prior_snapshot") for i, r in enumerate(prior_raw)]
    current_items = [extract_record(r, i + 1, ch) for i, (r, ch) in enumerate(current_raw)]

    counts = {
        "raw_current_records": len(current_items),
        "unique_canonical_items": 0,
        "new_discovery": 0,
        "version_update": 0,
        "retraction_or_erratum": 0,
        "delayed_ingest_backfill": 0,
        "old_literature_noise": 0,
        "duplicate_suppressed": 0,
        "unclassified_or_error": 0,
    }

    seen_in_batch: list[dict[str, Any]] = []
    tracked_items: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []

    for cur in current_items:
        # 1. Check duplicate inside current batch
        batch_dup_of = None
        batch_match_tier = ""
        for prev in seen_in_batch:
            ok, tier = same_paper(cur, prev)
            if ok:
                batch_dup_of = prev
                batch_match_tier = tier
                break

        if batch_dup_of is not None:
            # Check if batch duplicate carries a critical retraction or upgrade over seen_in_batch
            if cur["retracted_or_erratum"] and not batch_dup_of["retracted_or_erratum"]:
                uclass = "retraction_or_erratum"
                reason = f"Retraction/erratum notice paired with {batch_dup_of['canonical_key']} via {batch_match_tier}."
            elif batch_dup_of["publication_stage"] == "preprint" and cur["publication_stage"] == "published_journal":
                uclass = "version_update"
                reason = f"Published version upgrade paired with preprint {batch_dup_of['canonical_key']} via {batch_match_tier}."
            else:
                uclass = "duplicate_suppressed"
                reason = f"Cross-source duplicate of {batch_dup_of['canonical_key']} ({batch_match_tier})."
            canonical_key = batch_dup_of["canonical_key"]
        else:
            seen_in_batch.append(cur)
            canonical_key = cur["canonical_key"]

            # 2. Match against prior_snapshot
            prior_match = None
            prior_tier = ""
            for p in prior_items:
                ok, tier = same_paper(cur, p)
                if ok:
                    prior_match = p
                    prior_tier = tier
                    break

            pub_d = parse_date(cur["published_date"])
            idx_d = parse_date(cur["indexed_date"])

            if cur["retracted_or_erratum"]:
                uclass = "retraction_or_erratum"
                reason = "Record flagged retracted/withdrawn/erratum."
            elif prior_match is not None:
                upgraded = (
                    (prior_match["publication_stage"] == "preprint" and cur["publication_stage"] == "published_journal")
                    or (cur["arxiv_ver"] and prior_match["arxiv_ver"] and cur["arxiv_ver"] != prior_match["arxiv_ver"])
                    or (bool(cur["doi"]) and not prior_match["doi"])
                )
                if upgraded:
                    uclass = "version_update"
                    reason = (
                        f"Matched prior {prior_match['canonical_key']} ({prior_tier}); "
                        f"stage {prior_match['publication_stage']}->{cur['publication_stage']}, "
                        f"ver {prior_match['arxiv_ver'] or '-'}->{cur['arxiv_ver'] or '-'}."
                    )
                    canonical_key = prior_match["canonical_key"]
                else:
                    uclass = "duplicate_suppressed"
                    reason = f"Already present in prior_snapshot ({prior_match['canonical_key']}, {prior_tier}) with no version upgrade."
                    canonical_key = prior_match["canonical_key"]
            else:
                if win_start is not None:
                    grace_start = win_start - dt.timedelta(days=grace)
                    if pub_d is not None:
                        if pub_d >= grace_start and (win_end is None or pub_d <= win_end):
                            uclass = "new_discovery"
                            reason = f"Unseen in prior_snapshot; published_date {pub_d.isoformat()} within window."
                        elif pub_d < grace_start:
                            if idx_d is not None and idx_d >= win_start and (win_end is None or idx_d <= win_end):
                                uclass = "delayed_ingest_backfill"
                                reason = (
                                    f"published_date {pub_d.isoformat()} predates window_start {win_start.isoformat()}, "
                                    f"while indexed_date {idx_d.isoformat()} falls in window."
                                )
                            else:
                                uclass = "old_literature_noise"
                                reason = f"published_date {pub_d.isoformat()} predates window_start {win_start.isoformat()}."
                        else:
                            uclass = "old_literature_noise"
                            reason = f"published_date {pub_d.isoformat()} falls outside window_end."
                    elif idx_d is not None:
                        if idx_d >= win_start and (win_end is None or idx_d <= win_end):
                            uclass = "new_discovery"
                            reason = f"Unseen in prior_snapshot; indexed_date {idx_d.isoformat()} in window (published_date missing)."
                            uncertainties.append({
                                "issue_type": "missing_published_date",
                                "description": f"Record {cur['record_id']} lacks published_date; classified via indexed_date.",
                                "manual_review_target": f"record:{cur['record_id']}",
                            })
                        else:
                            uclass = "old_literature_noise"
                            reason = f"indexed_date {idx_d.isoformat()} outside window."
                    else:
                        uclass = "unclassified_or_error"
                        reason = "Both published_date and indexed_date missing; cannot verify window membership."
                        uncertainties.append({
                            "issue_type": "missing_dates",
                            "description": f"Record {cur['record_id']} lacks both published_date and indexed_date.",
                            "manual_review_target": f"record:{cur['record_id']}",
                        })
                else:
                    uclass = "new_discovery"
                    reason = "Unseen in prior_snapshot (no explicit window_start bound supplied)."

        counts[uclass] += 1
        emit_alert = uclass in ("new_discovery", "version_update", "retraction_or_erratum")
        entry = {
            "record_id": cur["record_id"],
            "canonical_key": canonical_key,
            "title": cur["title"],
            "doi": cur["doi"],
            "arxiv_base": cur["arxiv_base"],
            "arxiv_ver": cur["arxiv_ver"],
            "published_date": cur["published_date"],
            "indexed_date": cur["indexed_date"],
            "source_db": cur["source_db"],
            "source_channel": cur["source_channel"],
            "update_class": uclass,
            "classification_reason": reason,
            "alert_emitted": emit_alert,
        }
        tracked_items.append(entry)

        if emit_alert:
            prio = "critical" if uclass == "retraction_or_erratum" else ("high" if uclass == "new_discovery" else "medium")
            alerts.append({
                "canonical_key": canonical_key,
                "record_id": cur["record_id"],
                "title": cur["title"],
                "update_class": uclass,
                "priority": prio,
                "source_channel": cur["source_channel"],
                "idempotency_key": make_idempotency_key(sub_id, win_id, canonical_key, uclass),
            })

        if uclass == "retraction_or_erratum":
            uncertainties.append({
                "issue_type": "retraction_alert",
                "description": f"{cur['record_id']} ({canonical_key}) flagged as retraction/erratum.",
                "manual_review_target": f"canonical:{canonical_key}",
            })

    counts["unique_canonical_items"] = len({x["canonical_key"] for x in tracked_items})
    if retry_ledger:
        uncertainties.append({
            "issue_type": "source_fetch_errors",
            "description": f"Observed {len(retry_ledger)} upstream fetch/rate-limit/parse error(s).",
            "manual_review_target": "retry_ledger",
        })

    return {
        "case_id": case_id,
        "output_contract": case_data.get("output_contract", {}),
        "subscription_summary": {
            "subscription_id": sub_id,
            "window_id": win_id,
            "window_start": win_start.isoformat() if win_start else None,
            "window_end": win_end.isoformat() if win_end else None,
            "timezone": tz_name,
            "prior_snapshot_count": len(prior_items),
        },
        "delta_counts": counts,
        "tracked_items": tracked_items,
        "alerts": alerts,
        "retry_ledger": retry_ledger,
        "uncertainties": uncertainties,
        "inventory": inventory,
        "boundary_disclosure": {
            "live_remote_coverage": "not_checked_offline",
            "incremental_import_separated": True,
        },
    }


def render_markdown(data: dict[str, Any]) -> str:
    dc = data["delta_counts"]
    lines = [
        f"# Literature Discovery & Tracking Report (`{data['case_id']}`)",
        "",
        f"- **Subscription**: `{data['subscription_summary']['subscription_id']}` | Window `{data['subscription_summary']['window_id']}` (`{data['subscription_summary']['window_start']}` .. `{data['subscription_summary']['window_end']}` {data['subscription_summary']['timezone']})",
        f"- **Prior Snapshot Items**: {data['subscription_summary']['prior_snapshot_count']}",
        f"- **Raw Current Records**: {dc['raw_current_records']} | **Unique Canonical Items**: {dc['unique_canonical_items']}",
        f"- **Deltas**: new_discovery={dc['new_discovery']}, version_update={dc['version_update']}, retraction_or_erratum={dc['retraction_or_erratum']}, delayed_ingest_backfill={dc['delayed_ingest_backfill']}, old_literature_noise={dc['old_literature_noise']}, duplicate_suppressed={dc['duplicate_suppressed']}, unclassified_or_error={dc['unclassified_or_error']}",
        "",
        "## Emitted Alerts",
    ]
    if not data["alerts"]:
        lines.append("- None")
    else:
        for a in data["alerts"]:
            lines.append(f"- `[{a['priority']}]` `{a['update_class']}` `{a['canonical_key']}` (key=`{a['idempotency_key']}`): {a['title']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze incremental literature discovery & tracking.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    res = analyze_directory(Path(args.input_dir))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(f"Wrote tracking analysis to {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
