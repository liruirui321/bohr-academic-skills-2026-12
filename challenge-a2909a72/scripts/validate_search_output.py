#!/usr/bin/env python3
"""
V2.0.0 Non-deadlocking diagnostic validator for challenge-a2909a72 (Academic Literature Search).
- Auto-discovers --case-json, --analysis-json, --out-dir, and --input-dir
- Tolerates missing case.json or search_analysis.json cleanly
- Separates critical_errors (missing/invalid result.json, empty deliverable/result,
  case_id mismatch, missing required contract path file, placeholders) from advisory
  warnings (hit conservation, provenance, rank sequence, boundary disclosure, excerpt grounding).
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
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_LIVE_RE = re.compile(
    r"(?:verified live remote coverage|100% global literature recall|all worldwide publications retrieved)",
    re.I,
)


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


def collect_corpus_strings(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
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
                    critical_errors.append(f"output_contract missing or empty file: {spec['value']}")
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
    if FALSE_LIVE_RE.search(raw_dump):
        warnings.append("Output makes unverified live-remote or global recall claim")

    body_dict = body if isinstance(body, dict) else {}
    ds = body_dict.get("dedup_summary", {})
    if isinstance(ds, dict):
        if all(isinstance(ds.get(k), int) for k in ("raw_hits_count", "unique_candidates_count", "duplicates_merged_count")):
            if ds["unique_candidates_count"] + ds["duplicates_merged_count"] != ds["raw_hits_count"]:
                warnings.append("Dedup conservation mismatch: unique + duplicates_merged != raw_hits_count")
        if analysis_data:
            exp_u = analysis_data.get("dedup_summary", {}).get("unique_candidates_count")
            if isinstance(exp_u, int) and isinstance(ds.get("unique_candidates_count"), int) and ds["unique_candidates_count"] != exp_u:
                warnings.append(f"unique_candidates_count ({ds['unique_candidates_count']}) diverges from analyzer ({exp_u})")

    cands = body_dict.get("ranked_candidates", [])
    if isinstance(cands, list):
        seen_keys: set[str] = set()
        for idx, c in enumerate(cands):
            if not isinstance(c, dict):
                continue
            ckey = str(c.get("canonical_key", "")).strip()
            if not ckey:
                warnings.append(f"ranked_candidates[{idx}] missing canonical_key")
            elif ckey in seen_keys:
                warnings.append(f"Duplicate canonical_key in ranked_candidates: {ckey}")
            seen_keys.add(ckey)
            if not str(c.get("relevance_basis", "")).strip():
                warnings.append(f"ranked_candidates[{idx}] missing relevance_basis")
            prov = c.get("source_provenance", [])
            if not isinstance(prov, list) or len(prov) == 0:
                warnings.append(f"ranked_candidates[{idx}] missing source_provenance")
        if len(cands) > 1:
            ranks = [c.get("rank") for c in cands if isinstance(c, dict)]
            if ranks != list(range(1, len(cands) + 1)):
                warnings.append("ranked_candidates ranks should be consecutive 1..N")

    bd = body_dict.get("boundary_disclosure", {})
    if not isinstance(bd, dict) or not bd.get("live_remote_coverage"):
        warnings.append("result.boundary_disclosure.live_remote_coverage is recommended")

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

    conflicts = body_dict.get("metadata_conflicts", [])
    gaps = body_dict.get("query_gaps", [])
    unc = res.get("uncertainties", [])
    if ((isinstance(conflicts, list) and len(conflicts) > 0) or (isinstance(gaps, list) and len(gaps) > 0)):
        if not unc and status == "success":
            warnings.append("status='success' with empty uncertainties despite metadata_conflicts or query_gaps")

    return {
        "valid": len(critical_errors) == 0,
        "strict_fidelity_passed": len(critical_errors) == 0 and len(warnings) == 0,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate academic search result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    ana_p = resolve_existing([Path(args.analysis_json)] if args.analysis_json else [Path("/app/work/search_analysis.json"), Path.cwd() / "work/search_analysis.json"])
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
