#!/usr/bin/env python3
"""
V2.0.0 Non-deadlocking diagnostic validator for challenge-666fefb0 (Auto-Classification).
- Auto-discovers --case-json, --analysis-json, --out-dir, and --input-dir
- Tolerates missing case.json or classification_analysis.json cleanly
- Separates critical_errors (missing/invalid result.json, empty deliverable/result,
  case_id mismatch, missing required contract path file, placeholders) from advisory
  warnings (batch conservation, basis, sha256, target collision, tag cap, rollback plan).
- Exits 0 whenever critical_errors is empty so agents never deadlock.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "unable_to_determine", "failed"}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FABRICATED_ZOTERO_RE = re.compile(r"(?:synced with private zotero account|live zotero cloud verified)", re.I)
MAX_TAGS_PER_ITEM = 6


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def resolve_existing(candidates: list[Path]) -> Path | None:
    for c in candidates:
        if c and c.exists():
            return c
    return None


def resolve_default_dir(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def _read_text_resilient(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def collect_corpus_strings(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml", ".bib", ".ris"):
                try:
                    chunks.append(_read_text_resilient(p))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_data: dict[str, Any],
    analysis_data: dict[str, Any] | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    expected_case_id = str(case_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [f"Missing required {result_path}"], "errors": [f"Missing required {result_path}"], "warnings": []}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        msg = f"Invalid JSON in result.json: {exc}"
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [msg], "errors": [msg], "warnings": []}

    if not isinstance(res, dict):
        msg = "result.json must be a JSON object"
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [msg], "errors": [msg], "warnings": []}

    if expected_case_id and res.get("case_id") != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if not isinstance(spec, dict):
                if field_name not in res:
                    warnings.append(f"output_contract field '{field_name}' missing at top level")
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    if spec.get("required", True):
                        critical_errors.append(f"output_contract missing or empty file: {spec['value']}")
                    else:
                        warnings.append(f"optional output_contract path missing or empty: {spec['value']}")
            elif spec.get("required", False) and field_name not in res and field_name not in (res.get("result") or {}):
                warnings.append(f"output_contract missing required field: {field_name}")

    for req_key in ("result", "evidence", "status", "uncertainties"):
        if req_key not in res:
            warnings.append(f"Recommended top-level field '{req_key}' missing")

    raw_status = res.get("status")
    status = str(raw_status.get("code") if isinstance(raw_status, dict) else (raw_status or ""))
    if status and status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}")

    body = res.get("result")
    deliv = res.get("deliverable")
    if status in ("", "success", "partial") and not body and not deliv:
        critical_errors.append("Empty deliverable: both result and deliverable are empty")

    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        critical_errors.append("Output contains forbidden placeholder text")
    if FABRICATED_ZOTERO_RE.search(raw_dump):
        warnings.append("Output fabricates private Zotero account synchronization")

    body_dict = body if isinstance(body, dict) else {}
    cs = body_dict.get("classification_summary", {})
    req_cs = ("total_input_files", "classified_active_count", "duplicate_archived_count", "unhandled_or_anomalous_count")
    if isinstance(cs, dict) and all(isinstance(cs.get(k), int) for k in req_cs):
        acc = cs["classified_active_count"] + cs["duplicate_archived_count"] + cs["unhandled_or_anomalous_count"]
        if acc != cs["total_input_files"]:
            warnings.append(f"Batch conservation mismatch: active+dup+unhandled ({acc}) != total_input_files ({cs['total_input_files']})")
    if analysis_data:
        exp_tot = analysis_data.get("classification_summary", {}).get("total_input_files")
        if isinstance(exp_tot, int) and isinstance(cs.get("total_input_files"), int) and cs["total_input_files"] != exp_tot:
            warnings.append(f"total_input_files ({cs['total_input_files']}) diverges from analyzer ({exp_tot})")

    items = body_dict.get("classified_items", [])
    if isinstance(items, list):
        seen_targets: set[str] = set()
        for idx, it in enumerate(items):
            if not isinstance(it, dict):
                continue
            if not str(it.get("primary_category", "")).strip():
                warnings.append(f"classified_items[{idx}] missing primary_category")
            if not str(it.get("classification_basis", "")).strip():
                warnings.append(f"classified_items[{idx}] missing classification_basis")
            sha = str(it.get("sha256", ""))
            if sha and not SHA256_RE.match(sha):
                warnings.append(f"classified_items[{idx}] invalid sha256: {sha!r}")
            tgt = str(it.get("target_rel_path", "")).strip()
            if tgt and tgt in seen_targets:
                warnings.append(f"Target path collision (version overwrite risk): {tgt}")
            if tgt:
                seen_targets.add(tgt)
            tags = it.get("controlled_tags", [])
            if isinstance(tags, list) and len(tags) > MAX_TAGS_PER_ITEM:
                warnings.append(f"classified_items[{idx}] exceeds controlled tag cap ({len(tags)} > {MAX_TAGS_PER_ITEM})")
            if str(case_data.get("classification_mode") or "").lower() == "single_label" and it.get("secondary_categories"):
                warnings.append(f"classified_items[{idx}] has secondary_categories in single_label mode")

    ops = body_dict.get("operations_log", [])
    rb = body_dict.get("rollback_plan", [])
    if isinstance(items, list) and items:
        if not isinstance(ops, list) or len(ops) == 0:
            warnings.append("operations_log is empty despite classified items")
        if not isinstance(rb, list) or len(rb) == 0:
            warnings.append("rollback_plan is empty despite materialized items")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        warnings.append("evidence should be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir, analysis_data)
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                continue
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{idx}] verbatim_excerpt not found verbatim in local corpus")

    unc = res.get("uncertainties", [])
    if isinstance(cs.get("unhandled_or_anomalous_count"), int) and cs["unhandled_or_anomalous_count"] > 0:
        if status == "success" and not unc:
            warnings.append("status='success' with empty uncertainties when unhandled files exist")

    return {
        "valid": len(critical_errors) == 0,
        "strict_fidelity_passed": len(critical_errors) == 0 and len(warnings) == 0,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate auto-classification result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    ana_p = resolve_existing([Path(args.analysis_json)] if args.analysis_json else [Path("/app/work/classification_analysis.json"), Path.cwd() / "work/classification_analysis.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_dir("output")
    in_dir = resolve_existing([Path(args.input_dir)] if args.input_dir else ([case_p.parent] if case_p else []) + [Path("/input"), Path("/app/input"), Path.cwd() / "input"])

    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    analysis_data = json.loads(ana_p.read_text(encoding="utf-8", errors="replace")) if ana_p else None

    rep = validate(case_data, analysis_data, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
