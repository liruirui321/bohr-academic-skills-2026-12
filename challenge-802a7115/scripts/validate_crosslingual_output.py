#!/usr/bin/env python3
"""
10-point deterministic validator for challenge-802a7115
(Cross-Language Literature Search & View Alignment).
Non-deadlocking: advisory V2 enrichment hints go to warnings[] with exit 0;
only fatal contract/conservation/grounding/placeholder errors exit 1.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_VIEW_TYPES = {
    "original_body",
    "publisher_full_translation",
    "english_abstract_only",
    "non_english_abstract_only",
    "de_abstract_only",
    "fr_abstract_only",
    "zh_abstract_only",
    "ja_abstract_only",
    "pt_abstract_only",
    "es_abstract_only",
    "bilingual_edition",
    "exact_duplicate",
    "unknown_view",
}


def is_abstract_only_view(view_type: Any) -> bool:
    vt = str(view_type or "")
    return vt == "english_abstract_only" or vt.endswith("_abstract_only")
ALLOWED_ALIGN_STATUS = {
    "verified_in_corpus",
    "variant_matched",
    "unmatched_in_local_corpus",
    "mistranslation_risk_flagged",
}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_LIVE_RE = re.compile(
    r"(?:verified live remote coverage|live database coverage confirmed|100% unseen language coverage|newly discovered external study)",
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
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml", ".ris", ".bib"):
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
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif field_name not in res and field_name not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {field_name}")

    # 3. Top-level keys & status enum
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            errors.append(f"Missing top-level field '{req_key}' in result.json")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder & false live/unseen-language/new-study claim ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FALSE_LIVE_RE.search(raw_dump):
        errors.append("Output makes unverified live-remote, unseen-language, or fabricated-study claim")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    # 5. Corpus summary & Work/View conservation
    cs = body.get("corpus_summary", {})
    for k in ("raw_view_count", "unique_work_count", "exact_duplicate_count", "english_abstract_only_count"):
        if not isinstance(cs.get(k), int) or cs[k] < 0:
            errors.append(f"corpus_summary.{k} must be a non-negative integer")
    if all(isinstance(cs.get(k), int) for k in ("raw_view_count", "unique_work_count", "exact_duplicate_count")):
        if cs["unique_work_count"] > cs["raw_view_count"] - cs["exact_duplicate_count"]:
            errors.append("Conservation violation: unique_work_count > raw_view_count - exact_duplicate_count")

    analysis_data: dict[str, Any] | None = None
    if analysis_json_path and analysis_json_path.exists():
        analysis_data = json.loads(analysis_json_path.read_text(encoding="utf-8"))
        exp_raw = analysis_data.get("corpus_summary", {}).get("raw_view_count")
        if isinstance(exp_raw, int) and isinstance(cs.get("raw_view_count"), int) and cs["raw_view_count"] != exp_raw:
            errors.append(f"raw_view_count ({cs['raw_view_count']}) diverges from analyzer ({exp_raw})")

    # 6. View inventory attribution & abstract-only boundary
    views = body.get("view_inventory", [])
    view_map: dict[str, dict[str, Any]] = {}
    if not isinstance(views, list) or not views:
        errors.append("view_inventory must be a non-empty list")
    else:
        if isinstance(cs.get("raw_view_count"), int) and len(views) != cs["raw_view_count"]:
            errors.append(f"view_inventory length ({len(views)}) != corpus_summary.raw_view_count ({cs['raw_view_count']})")
        for idx, v in enumerate(views):
            if not isinstance(v, dict):
                errors.append(f"view_inventory[{idx}] must be an object")
                continue
            vid = str(v.get("view_id", ""))
            if vid in view_map:
                errors.append(f"Duplicate view_id in view_inventory: {vid}")
            view_map[vid] = v
            if v.get("view_type") not in ALLOWED_VIEW_TYPES:
                errors.append(f"view_inventory[{idx}] invalid view_type {v.get('view_type')!r}")
            for req in ("view_id", "canonical_work_id", "source", "doi", "body_language", "attribution"):
                if not str(v.get(req, "")).strip():
                    errors.append(f"view_inventory[{idx}] missing '{req}'")
            if is_abstract_only_view(v.get("view_type")) and v.get("full_body_accessible") is True:
                errors.append(f"view_inventory[{idx}] ({vid}) is abstract-only ({v.get('view_type')}) yet sets full_body_accessible=True")

    # 7. Canonical works consistency
    works = body.get("canonical_works", [])
    if isinstance(works, list) and isinstance(cs.get("unique_work_count"), int):
        if len(works) != cs["unique_work_count"]:
            errors.append(f"canonical_works length ({len(works)}) != unique_work_count ({cs['unique_work_count']})")

    # 8. Term alignment table & boundary declaration
    terms = body.get("term_alignment_table", [])
    if not isinstance(terms, list) or not terms:
        errors.append("term_alignment_table must be a non-empty list")
    else:
        for idx, t in enumerate(terms):
            if not isinstance(t, dict):
                errors.append(f"term_alignment_table[{idx}] must be an object")
                continue
            if t.get("alignment_status") not in ALLOWED_ALIGN_STATUS:
                errors.append(f"term_alignment_table[{idx}] invalid alignment_status {t.get('alignment_status')!r}")
            if not str(t.get("back_translation", "")).strip():
                errors.append(f"term_alignment_table[{idx}] missing back_translation")

    bdec = body.get("boundary_declaration", {})
    if not isinstance(bdec, dict) or bdec.get("unseen_language_claim") is True or bdec.get("new_study_claim") is True:
        errors.append("boundary_declaration must explicitly keep unseen_language_claim=False and new_study_claim=False")

    # 9. Evidence grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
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
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/analysis corpus")
            cited_vid = str(ev.get("view_id") or "")
            if cited_vid in view_map and is_abstract_only_view(view_map[cited_vid].get("view_type")) and ev.get("evidence_scope") == "full_body":
                errors.append(f"evidence[{idx}] claims full_body scope on abstract-only view {cited_vid}")

    # 10. Uncertainty honesty
    unc = res.get("uncertainties", [])
    if isinstance(cs.get("english_abstract_only_count"), int) and cs["english_abstract_only_count"] > 0:
        if not unc and status == "success":
            errors.append("status cannot be 'success' with empty uncertainties when english_abstract_only views exist")

    # Advisory V2 enrichment hints (non-deadlocking: warnings only, exit 0)
    for v2_field in ("language_coverage_summary", "language_bias_analysis"):
        if not body.get(v2_field):
            warnings.append(f"Advisory: V2 field '{v2_field}' absent in result")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate cross-language search result.json.")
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
