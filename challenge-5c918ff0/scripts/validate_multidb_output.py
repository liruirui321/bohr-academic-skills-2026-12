#!/usr/bin/env python3
"""12-point deterministic output, PRISMA & provenance validator for challenge-5c918ff0 (v1.4.0)."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_DEGRADATION = {"ok", "rate_limited", "unavailable", "schema_changed", "partial_timeout", "offline_snapshot_only"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_LIVE_RE = re.compile(r"(?:verified live remote coverage|100% global literature coverage|all live databases responded completely)", re.I)
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules"}


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def load_json_dict(path: Path, label: str) -> tuple[dict[str, Any] | None, str | None]:
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Non-RFC8259 constant: {c}")))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return None, f"{label} invalid JSON ({path.name}): {exc}"
    return (obj, None) if isinstance(obj, dict) else (None, f"{label} must be a JSON object ({path.name})")


def discover_case_json(explicit: str, input_dir: Path | None) -> Path | None:
    if explicit:
        return Path(explicit)
    for d in [x for x in (input_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials", Path.cwd()) if x and x.exists()]:
        for name in ("case.json", "input.json"):
            if (d / name).is_file() and not name.startswith("."):
                return d / name
    return None


def collect_corpus_strings(input_dir: Path | None, merge_data: dict[str, Any] | None) -> str:
    chunks = [json.dumps(merge_data, ensure_ascii=False)] if merge_data else []
    if input_dir and input_dir.exists() and input_dir.resolve() != Path.cwd().resolve():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and not p.name.startswith(".") and not any(s.startswith(".") or s in SKIP_DIRS for s in p.parts) and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml", ".ris", ".bib"):
                try: chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError: pass
    return norm_cmp(" ".join(chunks))


def validate(case_json_path: Path | None, merge_json_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
    errors, warnings = [], []
    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        loaded, cerr = load_json_dict(case_json_path, "case.json")
        if cerr or loaded is None:
            return {"valid": False, "errors": [cerr or "Invalid case.json"], "warnings": []}
        case_data = loaded
    elif case_json_path is not None:
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}
    else:
        warnings.append("case.json not found; skipping strict case_id check.")

    expected_cid, contract, result_path = case_data.get("case_id", ""), case_data.get("output_contract", {}), out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}
    res, rerr = load_json_dict(result_path, "result.json")
    if rerr or res is None:
        return {"valid": False, "errors": [rerr or "Invalid result.json"], "warnings": warnings}

    try:
        raw_dump = json.dumps(res, ensure_ascii=False, allow_nan=False)
    except ValueError as exc:
        return {"valid": False, "errors": [f"Non-RFC-8259 JSON value (NaN/Infinity): {exc}"], "warnings": warnings}

    if expected_cid and res.get("case_id") != expected_cid:
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res.get('case_id')!r}")
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False):
                if spec.get("type") == "path" and spec.get("value"):
                    tf = out_dir / str(spec["value"])
                    if not tf.exists() or tf.stat().st_size == 0: errors.append(f"output_contract missing or empty file: {spec['value']}")
                elif fname not in res and fname not in (res.get("result") if isinstance(res.get("result"), dict) else {}):
                    errors.append(f"output_contract missing required field: {fname}")

    errors.extend(f"Missing top-level field '{req}'" for req in ("result", "evidence", "status", "status_reason", "uncertainties") if req not in res)
    status = res.get("status")
    if status not in ALLOWED_STATUS: errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip(): errors.append("status_reason must be non-empty")
    if PLACEHOLDER_RE.search(raw_dump): errors.append("Output contains forbidden placeholder text")
    if FALSE_LIVE_RE.search(raw_dump): errors.append("Output makes unverified live-remote or global completeness claim")

    body = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
    if not isinstance(res.get("result"), dict): errors.append("result must be an object")

    ms = body.get("merge_summary", {})
    for k in ("raw_total_records", "duplicates_merged_count", "merged_unique_records"):
        if not isinstance(ms.get(k), int) or ms[k] < 0: errors.append(f"merge_summary.{k} must be a non-negative integer")
    if all(isinstance(ms.get(k), int) for k in ("raw_total_records", "duplicates_merged_count", "merged_unique_records")) and ms["raw_total_records"] - ms["duplicates_merged_count"] != ms["merged_unique_records"]:
        errors.append("Merge count imbalance: raw_total_records - duplicates_merged_count != merged_unique_records")
    if isinstance(pf := (ms.get("prisma_reconciliation") or {}).get("prisma_flow"), dict):
        eq1 = pf.get("identified_total", 0) - pf.get("duplicates_removed", 0) == pf.get("records_screened", -1)
        eq2 = pf.get("records_screened", -1) == pf.get("records_included_primary", 0) + pf.get("records_excluded_retracted", 0) + pf.get("records_excluded_erratum_notices", 0)
        if not (eq1 and eq2) or pf.get("prisma_equation_ok") is False:
            errors.append("PRISMA flow conservation equation failed")

    merge_data = None
    if merge_json_path and merge_json_path.exists():
        merge_data, merr = load_json_dict(merge_json_path, "merge_json")
        if merr: errors.append(merr)
    if merge_data:
        exp_raw = merge_data.get("merge_summary", {}).get("raw_total_records")
        if isinstance(exp_raw, int) and isinstance(ms.get("raw_total_records"), int) and ms["raw_total_records"] != exp_raw:
            errors.append(f"raw_total_records ({ms['raw_total_records']}) diverges from merge_json ({exp_raw})")

    corpus_norm = collect_corpus_strings(input_dir or (case_json_path.parent if case_json_path else None), merge_data)
    mrecs = body.get("merged_records", [])
    if not isinstance(mrecs, list) or not mrecs:
        errors.append("merged_records must be a non-empty list")
    else:
        if isinstance(ms.get("merged_unique_records"), int) and len(mrecs) != ms["merged_unique_records"]:
            errors.append(f"merged_records length ({len(mrecs)}) != merged_unique_records ({ms['merged_unique_records']})")
        seen_cids: set[str] = set()
        for idx, r in enumerate(mrecs):
            if not isinstance(r, dict): errors.append(f"merged_records[{idx}] must be an object"); continue
            cid = str(r.get("canonical_id") or "")
            if not cid or cid in seen_cids: errors.append(f"merged_records[{idx}] missing or duplicate canonical_id {cid!r}")
            seen_cids.add(cid)
            if not isinstance(r.get("source_dbs"), list) or not r["source_dbs"]: errors.append(f"merged_records[{idx}] missing non-empty source_dbs")
            if corpus_norm and (r_title := str(r.get("title") or "").strip()) and norm_cmp(r_title) not in corpus_norm:
                errors.append(f"merged_records[{idx}] fabricated/ungrounded title: {r_title[:50]!r}")
            if corpus_norm and (r_doi := str(r.get("doi") or "").strip()) and norm_cmp(r_doi) not in corpus_norm:
                errors.append(f"merged_records[{idx}] fabricated/ungrounded doi: {r_doi!r}")
            fp, fs = r.get("field_provenance"), r.get("field_status")
            if not isinstance(fp, dict) or not fp: errors.append(f"merged_records[{idx}] missing field_provenance")
            if not isinstance(fs, dict) or not fs: errors.append(f"merged_records[{idx}] missing field_status")
            elif isinstance(fp, dict):
                errors.extend(f"merged_records[{idx}] present field '{f}' lacks source attribution in field_provenance" for f, st in fs.items() if st == "present" and not str(fp.get(f) or "").strip())

    slog, degraded_seen = body.get("source_execution_log", []), False
    if not isinstance(slog, list) or not slog:
        errors.append("source_execution_log must be non-empty")
    else:
        for idx, s in enumerate(slog):
            if isinstance(s, dict):
                if (ds := s.get("degradation_status")) not in ALLOWED_DEGRADATION: errors.append(f"source_execution_log[{idx}] invalid degradation_status {ds!r}")
                degraded_seen = degraded_seen or ds in ("rate_limited", "unavailable", "schema_changed", "partial_timeout")

    bdec = body.get("boundary_declaration", {})
    if not isinstance(bdec, dict) or bdec.get("global_novelty_claim") is True: errors.append("boundary_declaration must set global_novelty_claim=False")
    if merge_data and merge_data.get("field_conflicts") and not body.get("field_conflicts"): errors.append("Detected cross-DB field conflicts must be preserved in field_conflicts")
    audit = body.get("database_bias_and_dedup_audit")
    if isinstance(audit, dict) and isinstance(audit.get("dedup_tier_breakdown"), dict):
        tiers = audit["dedup_tier_breakdown"]
        tsum = sum(int(tiers.get(k, 0)) for k in ("exact_doi", "exact_pmid", "exact_pmcid", "exact_arxiv_id", "fuzzy_title_author_year"))
        if isinstance(ms.get("duplicates_merged_count"), int) and tsum != ms["duplicates_merged_count"]:
            errors.append(f"dedup_tier_breakdown sum ({tsum}) != duplicates_merged_count ({ms['duplicates_merged_count']})")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence): errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    for idx, ev in enumerate(evidence if isinstance(evidence, list) else []):
        if not isinstance(ev, dict): errors.append(f"evidence[{idx}] must be an object"); continue
        errors.extend(f"evidence[{idx}] missing '{req}'" for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt") if not str(ev.get(req, "")).strip())
        if (ex := str(ev.get("verbatim_excerpt", ""))).strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
            errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in local corpus")

    if degraded_seen and not res.get("uncertainties") and status == "success": errors.append("status cannot be 'success' with empty uncertainties when source degradation occurred")
    if status == "success" and res.get("uncertainties"): errors.append("status cannot be 'success' when uncertainties is non-empty")
    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate multi-database search result.json.")
    for f in ("--case-json", "--merge-json", "--out-dir", "--input-dir", "--out"):
        ap.add_argument(f, default="")
    args = ap.parse_args()
    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = discover_case_json(args.case_json, in_dir)
    if not in_dir and case_path and case_path.exists(): in_dir = case_path.parent
    out_dir = Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else (Path.cwd() / "output"))
    merge_p = Path(args.merge_json) if args.merge_json else next((c for c in (Path("/app/work/multidb_merge.json"), Path.cwd() / "work" / "multidb_merge.json") if c.exists()), None)
    rep = validate(case_path, merge_p, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
