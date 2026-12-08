#!/usr/bin/env python3
"""10-point deterministic output & provenance validator for challenge-802a7115."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_VIEW_TYPES = {
    "original_body", "publisher_full_translation", "english_abstract_only", "non_english_abstract_only",
    "de_abstract_only", "fr_abstract_only", "zh_abstract_only", "ja_abstract_only", "pt_abstract_only",
    "es_abstract_only", "ru_abstract_only", "ar_abstract_only", "bilingual_edition", "exact_duplicate", "unknown_view",
}
ALLOWED_ALIGN_STATUS = {"verified_in_corpus", "variant_matched", "unmatched_in_local_corpus", "mistranslation_risk_flagged"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_LIVE_RE = re.compile(r"(?:verified live remote coverage|live database coverage confirmed|100% unseen language coverage|newly discovered external study)", re.I)
TEXT_EXTS = {".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml", ".ris", ".bib"}


def is_abstract_only_view(view_type: Any) -> bool:
    vt = str(view_type or "")
    return vt == "english_abstract_only" or vt.endswith("_abstract_only")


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
        errors.append("status_reason must be a non-empty string")

    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FALSE_LIVE_RE.search(raw_dump):
        errors.append("Output makes unverified live-remote, unseen-language, or fabricated-study claim")

    body = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
    if not isinstance(res.get("result"), dict):
        errors.append("result must be an object")

    cs = body.get("corpus_summary", {})
    errors.extend(f"corpus_summary.{k} must be a non-negative integer" for k in ("raw_view_count", "unique_work_count", "exact_duplicate_count", "english_abstract_only_count") if not isinstance(cs.get(k), int) or cs[k] < 0)
    if all(isinstance(cs.get(k), int) for k in ("raw_view_count", "unique_work_count", "exact_duplicate_count")) and cs["unique_work_count"] > cs["raw_view_count"] - cs["exact_duplicate_count"]:
        errors.append("Conservation violation: unique_work_count > raw_view_count - exact_duplicate_count")

    analysis_data = json.loads(analysis_json_path.read_text(encoding="utf-8")) if (analysis_json_path and analysis_json_path.exists()) else None
    if analysis_data and isinstance(exp_raw := analysis_data.get("corpus_summary", {}).get("raw_view_count"), int) and isinstance(cs.get("raw_view_count"), int) and cs["raw_view_count"] != exp_raw:
        errors.append(f"raw_view_count ({cs['raw_view_count']}) diverges from analyzer ({exp_raw})")

    view_map: dict[str, dict[str, Any]] = {}
    if isinstance(views := body.get("view_inventory", []), list) and views:
        if isinstance(cs.get("raw_view_count"), int) and len(views) != cs["raw_view_count"]:
            errors.append(f"view_inventory length ({len(views)}) != corpus_summary.raw_view_count ({cs['raw_view_count']})")
        for idx, v in enumerate(views):
            if not isinstance(v, dict):
                errors.append(f"view_inventory[{idx}] must be an object")
                continue
            if (vid := str(v.get("view_id", ""))) in view_map:
                errors.append(f"Duplicate view_id in view_inventory: {vid}")
            view_map[vid] = v
            if v.get("view_type") not in ALLOWED_VIEW_TYPES:
                errors.append(f"view_inventory[{idx}] invalid view_type {v.get('view_type')!r}")
            errors.extend(f"view_inventory[{idx}] missing '{req}'" for req in ("view_id", "canonical_work_id", "source", "doi", "body_language", "attribution") if not str(v.get(req, "")).strip())
            if is_abstract_only_view(v.get("view_type")) and v.get("full_body_accessible") is True:
                errors.append(f"view_inventory[{idx}] ({vid}) is abstract-only ({v.get('view_type')}) yet sets full_body_accessible=True")
    else:
        errors.append("view_inventory must be a non-empty list")

    works = body.get("canonical_works", [])
    if isinstance(works, list) and isinstance(cs.get("unique_work_count"), int) and len(works) != cs["unique_work_count"]:
        errors.append(f"canonical_works length ({len(works)}) != unique_work_count ({cs['unique_work_count']})")

    if isinstance(terms := body.get("term_alignment_table", []), list) and terms:
        for idx, t in enumerate(terms):
            if not isinstance(t, dict):
                errors.append(f"term_alignment_table[{idx}] must be an object")
            else:
                if t.get("alignment_status") not in ALLOWED_ALIGN_STATUS:
                    errors.append(f"term_alignment_table[{idx}] invalid alignment_status {t.get('alignment_status')!r}")
                if not str(t.get("back_translation", "")).strip():
                    errors.append(f"term_alignment_table[{idx}] missing back_translation")
    else:
        errors.append("term_alignment_table must be a non-empty list")

    bdec = body.get("boundary_declaration", {})
    if not isinstance(bdec, dict) or bdec.get("unseen_language_claim") is True or bdec.get("new_study_claim") is True:
        errors.append("boundary_declaration must explicitly keep unseen_language_claim=False and new_study_claim=False")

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
            errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/analysis corpus")
        cited_vid = str(ev.get("view_id") or "")
        if cited_vid in view_map and is_abstract_only_view(view_map[cited_vid].get("view_type")) and ev.get("evidence_scope") == "full_body":
            errors.append(f"evidence[{idx}] claims full_body scope on abstract-only view {cited_vid}")

    unc = res.get("uncertainties", [])
    if isinstance(cs.get("english_abstract_only_count"), int) and cs["english_abstract_only_count"] > 0 and not unc and status == "success":
        errors.append("status cannot be 'success' with empty uncertainties when english_abstract_only views exist")
    if status == "success" and unc:
        errors.append("status cannot be 'success' when uncertainties is non-empty")
    warnings.extend(f"Advisory: V2 field '{f}' absent in result" for f in ("language_coverage_summary", "language_bias_analysis") if not body.get(f))
    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate cross-language search result.json.")
    for opt in ("--case-json", "--analysis-json", "--out-dir", "--input-dir", "--out"):
        ap.add_argument(opt, default="")
    args = ap.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    case_path = discover_case_json(args.case_json, in_dir)
    out_dir = Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else Path.cwd() / "output")
    ana_p = Path(args.analysis_json) if args.analysis_json else next((c for c in (Path("/app/work/crosslingual_analysis.json"), Path.cwd() / "work" / "crosslingual_analysis.json") if c.exists()), None)
    rep = validate(case_path, ana_p, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
