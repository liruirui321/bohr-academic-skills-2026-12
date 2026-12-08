#!/usr/bin/env python3
"""10-point deterministic output & provenance validator for challenge-1e85736f."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
DELTA_CLASSES = ("new_discovery", "version_update", "retraction_or_erratum", "delayed_ingest_backfill", "old_literature_noise", "duplicate_suppressed", "unclassified_or_error")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_GLOBAL_RE = re.compile(r"(?:verified live remote coverage|100% global latest|all latest \d{4} publications worldwide|live global novelty verified)", re.I)
TEXT_EXTS = {".json", ".jsonl", ".ndjson", ".txt", ".md", ".csv", ".tsv", ".xml", ".bib", ".ris"}


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _has_non_hidden(d: Path) -> bool:
    return d.exists() and d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())


def discover_input_dir(explicit: str = "", case_json: str = "") -> Path:
    if explicit and Path(explicit).is_dir():
        return Path(explicit)
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials"):
        if _has_non_hidden(cand):
            return cand
    return Path.cwd()


def discover_case_json(explicit: str, input_dir: Path | None) -> Path | None:
    if explicit:
        return Path(explicit)
    for d in [x for x in (input_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials", Path.cwd()) if x and _has_non_hidden(x)]:
        for name in ("case.json", "input.json"):
            if (d / name).exists():
                return d / name
    return None


def collect_corpus_strings(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks = [json.dumps(analysis_data, ensure_ascii=False)] if analysis_data else []
    if input_dir and input_dir.exists() and input_dir.resolve() != Path.cwd().resolve():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in TEXT_EXTS:
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(case_json_path: Path | None, analysis_json_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
    errors, warnings = [], []
    if case_json_path is None or not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}
    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    expected_cid, contract, result_path = case_data.get("case_id", ""), case_data.get("output_contract", {}), out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}
    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    if res.get("case_id") != expected_cid:
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res.get('case_id')!r}")
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if (fname in ("result.json", "result_json") or (isinstance(spec, dict) and spec.get("type") == "path")) and fname in res:
                errors.append(f"Leaked output_contract path spec '{fname}' into top-level result.json")
            if isinstance(spec, dict) and spec.get("required", False):
                if spec.get("type") == "path" and spec.get("value"):
                    if not (tf := out_dir / str(spec["value"])).exists() or tf.stat().st_size == 0:
                        errors.append(f"output_contract missing or empty file: {spec['value']}")
                elif fname not in res and fname not in res.get("result", {}):
                    errors.append(f"output_contract missing required field: {fname}")

    errors.extend(f"Missing top-level field '{k}' in result.json" for k in ("result", "evidence", "status", "status_reason", "uncertainties") if k not in res)
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty")

    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FALSE_GLOBAL_RE.search(raw_dump):
        errors.append("Output makes unverified live-remote or global-latest publication claim")

    body = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
    if not isinstance(res.get("result"), dict):
        errors.append("result must be an object")
    dc = body.get("delta_counts", {})
    errors.extend(f"delta_counts.{k} must be a non-negative integer" for k in ("raw_current_records", "unique_canonical_items", *DELTA_CLASSES) if not isinstance(dc.get(k), int) or dc[k] < 0)
    if all(isinstance(dc.get(k), int) for k in ("raw_current_records", *DELTA_CLASSES)) and sum(dc[c] for c in DELTA_CLASSES) != dc["raw_current_records"]:
        errors.append("Delta conservation mismatch: sum(classes) != raw_current_records")

    analysis_data = json.loads(analysis_json_path.read_text(encoding="utf-8")) if (analysis_json_path and analysis_json_path.exists()) else None
    if analysis_data and isinstance(exp_raw := analysis_data.get("delta_counts", {}).get("raw_current_records"), int) and isinstance(dc.get("raw_current_records"), int) and dc["raw_current_records"] != exp_raw:
        errors.append(f"raw_current_records ({dc['raw_current_records']}) diverges from analyzer ({exp_raw})")

    tracked, alerts = body.get("tracked_items", []), body.get("alerts", [])
    if isinstance(tracked, list) and isinstance(dc.get("raw_current_records"), int) and tracked and len(tracked) != dc["raw_current_records"]:
        errors.append(f"tracked_items length ({len(tracked)}) != raw_current_records ({dc['raw_current_records']})")
    if isinstance(alerts, list):
        seen_idemp: set[str] = set()
        for idx, al in enumerate(alerts):
            if not isinstance(al, dict):
                errors.append(f"alerts[{idx}] must be an object")
                continue
            if al.get("update_class") in ("duplicate_suppressed", "old_literature_noise"):
                errors.append(f"alerts[{idx}] leaked suppressed class {al.get('update_class')!r}")
            ikey = str(al.get("idempotency_key", "")).strip()
            if not ikey or ikey in seen_idemp:
                errors.append(f"alerts[{idx}] missing or duplicate idempotency_key")
            seen_idemp.add(ikey)
        if isinstance(dg := body.get("monitoring_digest"), dict):
            if dg.get("total_actionable_alerts") is not None and dg["total_actionable_alerts"] != len(alerts):
                errors.append("monitoring_digest.total_actionable_alerts != len(alerts)")
            if isinstance(dg.get("new_alerts_to_send"), int) and isinstance(dg.get("suppressed_already_notified"), int) and dg["new_alerts_to_send"] + dg["suppressed_already_notified"] != len(alerts):
                errors.append("monitoring_digest alert sum != len(alerts)")

    if isinstance(tracked, list):
        warnings.extend(f"tracked_items[{i}] emitted alert for delayed_ingest_backfill" for i, ti in enumerate(tracked) if isinstance(ti, dict) and ti.get("update_class") == "delayed_ingest_backfill" and ti.get("alert_emitted") is True)
    if not isinstance(bd := body.get("boundary_disclosure", {}), dict) or not bd.get("live_remote_coverage"):
        errors.append("result.boundary_disclosure.live_remote_coverage is required")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, analysis_data)
    for idx, ev in enumerate(evidence if isinstance(evidence, list) else []):
        if not isinstance(ev, dict):
            errors.append(f"evidence[{idx}] must be an object")
            continue
        errors.extend(f"evidence[{idx}] missing '{req}'" for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt") if not str(ev.get(req, "")).strip())
        if (ex := str(ev.get("verbatim_excerpt", ""))).strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
            errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local corpus")

    unc, retry_ledger = res.get("uncertainties", []), body.get("retry_ledger", [])
    if ((isinstance(dc.get("retraction_or_erratum"), int) and dc["retraction_or_erratum"] > 0) or (isinstance(retry_ledger, list) and retry_ledger)) and not unc and status == "success":
        errors.append("status cannot be 'success' with empty uncertainties when retractions or fetch errors exist")
    if status == "success" and unc:
        errors.append("status cannot be 'success' when uncertainties is non-empty")
    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate literature tracking result.json.")
    for opt in ("--case-json", "--analysis-json", "--out-dir", "--input-dir", "--out"):
        ap.add_argument(opt, default="")
    args = ap.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    case_path = discover_case_json(args.case_json, in_dir)
    out_dir = Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else Path.cwd() / "output")
    ana_p = Path(args.analysis_json) if args.analysis_json else next((c for c in (Path("/app/work/tracking_analysis.json"), Path.cwd() / "work" / "tracking_analysis.json") if c.exists()), None)
    rep = validate(case_path, ana_p, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
