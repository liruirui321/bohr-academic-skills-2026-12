#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-a2909a72
(Academic Literature Search).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_LIVE_RE = re.compile(
    r"(?:verified live remote coverage|100% global literature recall|all worldwide publications retrieved)",
    re.I,
)


def read_text_safe(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml", ".bib", ".ris", ".enw"):
                try:
                    chunks.append(read_text_safe(p))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path | None,
    analysis_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            loaded = json.loads(read_text_safe(case_json_path))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError as exc:
            warnings.append(f"case.json invalid JSON: {exc}")

    expected_case_id = str(case_data.get("case_id", ""))
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}

    try:
        res = json.loads(read_text_safe(result_path))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    # 1. case_id match (when case.json specifies one)
    if expected_case_id and res.get("case_id") != expected_case_id:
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
            elif field_name not in res and field_name not in (res.get("result") or {}):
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

    # 4. Placeholder & false global recall claim ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FALSE_LIVE_RE.search(raw_dump):
        errors.append("Output makes unverified live-remote or global recall claim")

    # 5. Dedup hit conservation
    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    ds = body.get("dedup_summary", {})
    for k in ("raw_hits_count", "unique_candidates_count", "duplicates_merged_count"):
        if k not in ds or not isinstance(ds.get(k), int) or ds[k] < 0:
            errors.append(f"dedup_summary.{k} must be a non-negative integer")
    if all(isinstance(ds.get(k), int) for k in ("raw_hits_count", "unique_candidates_count", "duplicates_merged_count")):
        if ds["unique_candidates_count"] + ds["duplicates_merged_count"] != ds["raw_hits_count"]:
            errors.append("Dedup conservation mismatch: unique + duplicates_merged != raw_hits_count")

    analysis_data: dict[str, Any] | None = None
    if analysis_json_path and analysis_json_path.exists():
        analysis_data = json.loads(read_text_safe(analysis_json_path))
        exp_u = analysis_data.get("dedup_summary", {}).get("unique_candidates_count")
        if isinstance(exp_u, int) and isinstance(ds.get("unique_candidates_count"), int) and ds["unique_candidates_count"] != exp_u:
            warnings.append(f"unique_candidates_count ({ds['unique_candidates_count']}) differs from analyzer ({exp_u}); verify manual deduplication.")

    # 6. Candidate provenance & relevance basis completeness
    cands = body.get("ranked_candidates", [])
    if isinstance(cands, list):
        if isinstance(ds.get("unique_candidates_count"), int) and len(cands) != ds["unique_candidates_count"]:
            errors.append(f"ranked_candidates length ({len(cands)}) != unique_candidates_count ({ds['unique_candidates_count']})")
        seen_keys: set[str] = set()
        seen_ids: dict[str, set[str]] = {k: set() for k in ("doi", "pmid", "pmcid", "arxiv_id")}
        for idx, c in enumerate(cands):
            if not isinstance(c, dict):
                errors.append(f"ranked_candidates[{idx}] must be an object")
                continue
            ckey = str(c.get("canonical_key", "")).strip()
            if not ckey:
                errors.append(f"ranked_candidates[{idx}] missing canonical_key")
            elif ckey in seen_keys:
                errors.append(f"Duplicate canonical_key in ranked_candidates: {ckey}")
            seen_keys.add(ckey)
            for id_field in ("doi", "pmid", "pmcid", "arxiv_id"):
                raw_id = str(c.get(id_field) or "").strip().lower()
                if id_field == "doi":
                    raw_id = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", raw_id)
                if raw_id:
                    if raw_id in seen_ids[id_field]:
                        errors.append(f"Duplicate {id_field} in ranked_candidates: {raw_id}")
                    seen_ids[id_field].add(raw_id)
            if not str(c.get("relevance_basis", "")).strip():
                errors.append(f"ranked_candidates[{idx}] missing relevance_basis")
            prov = c.get("source_provenance", [])
            if not isinstance(prov, list) or len(prov) == 0:
                errors.append(f"ranked_candidates[{idx}] missing source_provenance")
            else:
                for p_idx, pv in enumerate(prov):
                    if not isinstance(pv, dict) or not str(pv.get("source_db", "")).strip() or not str(pv.get("locator", "")).strip():
                        errors.append(f"ranked_candidates[{idx}].source_provenance[{p_idx}] missing source_db or locator")

    # 7. Descending rank order check
    if isinstance(cands, list) and len(cands) > 1:
        ranks = [c.get("rank") for c in cands if isinstance(c, dict)]
        if ranks != list(range(1, len(cands) + 1)):
            errors.append("ranked_candidates ranks must be consecutive 1..N")

    # 8. Boundary disclosure check
    bd = body.get("boundary_disclosure", {})
    if not isinstance(bd, dict) or not bd.get("live_remote_coverage"):
        errors.append("result.boundary_disclosure.live_remote_coverage is required")

    # 9. Evidence grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    in_dir_eff = input_dir or (case_json_path.parent if case_json_path and case_json_path.exists() else None)
    corpus_norm = collect_corpus_strings(in_dir_eff, analysis_data)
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

    # 10. Uncertainty honesty when metadata conflicts or query gaps exist
    conflicts = body.get("metadata_conflicts", [])
    gaps = body.get("query_gaps", [])
    unc = res.get("uncertainties", [])
    if (isinstance(conflicts, list) and len(conflicts) > 0) or (isinstance(gaps, list) and len(gaps) > 0):
        if not unc and status == "success":
            errors.append("status cannot be 'success' with empty uncertainties when metadata_conflicts or query_gaps exist")

    # Advisory diagnostics (non-deadlocking)
    if "inclusion_exclusion_summary" not in body and "inclusion_exclusion_audit" not in body:
        warnings.append("Recommended inclusion_exclusion_summary/audit missing from result")
    if "coverage_risk_report" not in body:
        warnings.append("Recommended coverage_risk_report missing from result")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate academic search result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json) if args.case_json else None,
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
