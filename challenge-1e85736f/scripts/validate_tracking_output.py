#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-1e85736f
(Literature Discovery & Incremental Tracking).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
DELTA_CLASSES = (
    "new_discovery",
    "version_update",
    "retraction_or_erratum",
    "delayed_ingest_backfill",
    "old_literature_noise",
    "duplicate_suppressed",
    "unclassified_or_error",
)
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_GLOBAL_RE = re.compile(
    r"(?:verified live remote coverage|100% global latest|all latest \d{4} publications worldwide|live global novelty verified)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".ndjson", ".txt", ".md", ".csv", ".tsv", ".xml", ".bib", ".ris"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    analysis_json_path: Path | None,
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

    # 1. case_id match
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract compliance
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            ftype = spec.get("type")
            fval = spec.get("value")
            if ftype == "path" and fval:
                target_file = out_dir / str(fval)
                if not target_file.exists() or target_file.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {fval}")
            elif field_name not in res and field_name not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {field_name}")

    # 3. Top-level keys & status
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            errors.append(f"Missing top-level field '{req_key}' in result.json")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder & false global novelty / live remote claims ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FALSE_GLOBAL_RE.search(raw_dump):
        errors.append("Output makes unverified live-remote or global-latest publication claim")

    # 5. Delta count conservation
    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    dc = body.get("delta_counts", {})
    for k in ("raw_current_records", "unique_canonical_items", *DELTA_CLASSES):
        if k not in dc or not isinstance(dc.get(k), int) or dc[k] < 0:
            errors.append(f"delta_counts.{k} must be a non-negative integer")
    if all(isinstance(dc.get(k), int) for k in ("raw_current_records", *DELTA_CLASSES)):
        class_sum = sum(dc[c] for c in DELTA_CLASSES)
        if class_sum != dc["raw_current_records"]:
            errors.append(f"Delta conservation mismatch: sum(classes)={class_sum} != raw_current_records={dc['raw_current_records']}")

    # Cross-check with deterministic analyzer
    analysis_data: dict[str, Any] | None = None
    if analysis_json_path and analysis_json_path.exists():
        analysis_data = json.loads(analysis_json_path.read_text(encoding="utf-8"))
        exp_raw = analysis_data.get("delta_counts", {}).get("raw_current_records")
        if isinstance(exp_raw, int) and isinstance(dc.get("raw_current_records"), int) and dc["raw_current_records"] != exp_raw:
            errors.append(f"raw_current_records ({dc['raw_current_records']}) diverges from analyzer ({exp_raw})")

    # 6. Tracked items consistency & no suppressed duplicate leaked to alerts
    tracked = body.get("tracked_items", [])
    alerts = body.get("alerts", [])
    if isinstance(tracked, list) and isinstance(dc.get("raw_current_records"), int) and tracked:
        if len(tracked) != dc["raw_current_records"]:
            errors.append(f"tracked_items length ({len(tracked)}) != raw_current_records ({dc['raw_current_records']})")
    if isinstance(alerts, list):
        seen_idemp: set[str] = set()
        for idx, al in enumerate(alerts):
            if not isinstance(al, dict):
                errors.append(f"alerts[{idx}] must be an object")
                continue
            uclass = al.get("update_class")
            if uclass in ("duplicate_suppressed", "old_literature_noise"):
                errors.append(f"alerts[{idx}] leaked suppressed class {uclass!r}")
            ikey = str(al.get("idempotency_key", "")).strip()
            if not ikey:
                errors.append(f"alerts[{idx}] missing idempotency_key")
            elif ikey in seen_idemp:
                errors.append(f"Duplicate idempotency_key in alerts: {ikey}")
            seen_idemp.add(ikey)
        digest = body.get("monitoring_digest")
        if isinstance(digest, dict):
            if digest.get("total_actionable_alerts") is not None and digest.get("total_actionable_alerts") != len(alerts):
                errors.append("monitoring_digest.total_actionable_alerts != len(alerts)")
            if (
                isinstance(digest.get("new_alerts_to_send"), int)
                and isinstance(digest.get("suppressed_already_notified"), int)
                and digest["new_alerts_to_send"] + digest["suppressed_already_notified"] != len(alerts)
            ):
                errors.append("monitoring_digest alert sum != len(alerts)")

    # 7. Delayed backfill integrity: delayed_ingest_backfill must not have alert_emitted=True labeled as new_discovery
    if isinstance(tracked, list):
        for idx, ti in enumerate(tracked):
            if not isinstance(ti, dict):
                continue
            if ti.get("update_class") == "delayed_ingest_backfill" and ti.get("alert_emitted") is True:
                warnings.append(f"tracked_items[{idx}] emitted alert for delayed_ingest_backfill")

    # 8. Boundary disclosure check
    bd = body.get("boundary_disclosure", {})
    if not isinstance(bd, dict) or not bd.get("live_remote_coverage"):
        errors.append("result.boundary_disclosure.live_remote_coverage is required")

    # 9. Evidence grounding check
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, analysis_data)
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
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local corpus")

    # 10. Uncertainty honesty when retractions or retry errors exist
    unc = res.get("uncertainties", [])
    retry_ledger = body.get("retry_ledger", [])
    if (isinstance(dc.get("retraction_or_erratum"), int) and dc["retraction_or_erratum"] > 0) or (isinstance(retry_ledger, list) and len(retry_ledger) > 0):
        if not unc and status == "success":
            errors.append("status cannot be 'success' with empty uncertainties when retractions or fetch errors exist")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate literature tracking result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.analysis_json) if args.analysis_json else None,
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
