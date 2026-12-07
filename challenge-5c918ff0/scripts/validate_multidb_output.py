#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-5c918ff0
(Multi-Database Federated Search & Merge Provenance).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_DEGRADATION = {"ok", "rate_limited", "unavailable", "schema_changed", "partial_timeout", "offline_snapshot_only"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_LIVE_RE = re.compile(
    r"(?:verified live remote coverage|100% global literature coverage|all live databases responded completely)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, merge_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if merge_data:
        chunks.append(json.dumps(merge_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    merge_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}
    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    expected_case_id = case_data.get("case_id", "")
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}
    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    # 1. case_id
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fname not in res and fname not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {fname}")

    # 3. Top-level keys & status
    for req in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req not in res:
            errors.append(f"Missing top-level field '{req}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty")

    # 4. Placeholder & false live/global-novelty claim ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FALSE_LIVE_RE.search(raw_dump):
        errors.append("Output makes unverified live-remote or global completeness claim")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    # 5. Merge count conservation
    ms = body.get("merge_summary", {})
    for k in ("raw_total_records", "duplicates_merged_count", "merged_unique_records"):
        if not isinstance(ms.get(k), int) or ms[k] < 0:
            errors.append(f"merge_summary.{k} must be a non-negative integer")
    if all(isinstance(ms.get(k), int) for k in ("raw_total_records", "duplicates_merged_count", "merged_unique_records")):
        if ms["raw_total_records"] - ms["duplicates_merged_count"] != ms["merged_unique_records"]:
            errors.append("Merge count imbalance: raw_total_records - duplicates_merged_count != merged_unique_records")

    merge_data: dict[str, Any] | None = None
    if merge_json_path and merge_json_path.exists():
        merge_data = json.loads(merge_json_path.read_text(encoding="utf-8"))
        exp_raw = merge_data.get("merge_summary", {}).get("raw_total_records")
        if isinstance(exp_raw, int) and isinstance(ms.get("raw_total_records"), int) and ms["raw_total_records"] != exp_raw:
            errors.append(f"raw_total_records ({ms['raw_total_records']}) diverges from merge_json ({exp_raw})")

    # 6. Merged records & per-field provenance completeness
    mrecs = body.get("merged_records", [])
    if not isinstance(mrecs, list) or not mrecs:
        errors.append("merged_records must be a non-empty list")
    else:
        if isinstance(ms.get("merged_unique_records"), int) and len(mrecs) != ms["merged_unique_records"]:
            errors.append(f"merged_records length ({len(mrecs)}) != merged_unique_records ({ms['merged_unique_records']})")
        seen_cids: set[str] = set()
        for idx, r in enumerate(mrecs):
            if not isinstance(r, dict):
                errors.append(f"merged_records[{idx}] must be an object")
                continue
            cid = str(r.get("canonical_id") or "")
            if not cid or cid in seen_cids:
                errors.append(f"merged_records[{idx}] missing or duplicate canonical_id {cid!r}")
            seen_cids.add(cid)
            if not isinstance(r.get("source_dbs"), list) or not r["source_dbs"]:
                errors.append(f"merged_records[{idx}] missing non-empty source_dbs")
            fp = r.get("field_provenance")
            fs = r.get("field_status")
            if not isinstance(fp, dict) or not fp:
                errors.append(f"merged_records[{idx}] missing field_provenance")
            if not isinstance(fs, dict) or not fs:
                errors.append(f"merged_records[{idx}] missing field_status")
            elif isinstance(fp, dict):
                for f, st in fs.items():
                    if st == "present" and not str(fp.get(f) or "").strip():
                        errors.append(f"merged_records[{idx}] present field '{f}' lacks source attribution in field_provenance")

    # 7. Source execution log & honest degradation
    slog = body.get("source_execution_log", [])
    degraded_seen = False
    if not isinstance(slog, list) or not slog:
        errors.append("source_execution_log must be non-empty")
    else:
        for idx, s in enumerate(slog):
            if not isinstance(s, dict):
                continue
            ds = s.get("degradation_status")
            if ds not in ALLOWED_DEGRADATION:
                errors.append(f"source_execution_log[{idx}] invalid degradation_status {ds!r}")
            if ds in ("rate_limited", "unavailable", "schema_changed", "partial_timeout"):
                degraded_seen = True

    # 8. Field conflicts, audit & boundary declaration
    bdec = body.get("boundary_declaration", {})
    if not isinstance(bdec, dict) or bdec.get("global_novelty_claim") is True:
        errors.append("boundary_declaration must set global_novelty_claim=False")
    if merge_data and merge_data.get("field_conflicts") and not body.get("field_conflicts"):
        errors.append("Detected cross-DB field conflicts must be preserved in field_conflicts")
    audit = body.get("database_bias_and_dedup_audit")
    if isinstance(audit, dict) and isinstance(audit.get("dedup_tier_breakdown"), dict):
        tiers = audit["dedup_tier_breakdown"]
        tier_sum = sum(
            int(tiers.get(k, 0))
            for k in ("exact_doi", "exact_pmid", "exact_pmcid", "exact_arxiv_id", "fuzzy_title_author_year")
        )
        if isinstance(ms.get("duplicates_merged_count"), int) and tier_sum != ms["duplicates_merged_count"]:
            errors.append(
                f"dedup_tier_breakdown sum ({tier_sum}) != duplicates_merged_count ({ms['duplicates_merged_count']})"
            )

    # 9. Evidence grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, merge_data)
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{idx}] must be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    errors.append(f"evidence[{idx}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in local corpus")

    # 10. Uncertainty honesty when degraded sources or conflicts exist
    unc = res.get("uncertainties", [])
    if degraded_seen and not unc and status == "success":
        errors.append("status cannot be 'success' with empty uncertainties when source degradation occurred")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate multi-database search result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--merge-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.merge_json) if args.merge_json else None,
        Path(args.out_dir),
        Path(args.input_dir) if args.input_dir else None,
    )
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
