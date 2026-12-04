#!/usr/bin/env python3
"""
Non-deadlocking deterministic validator for challenge-51977f9b (Harbor V2).

Critical errors (exit 1) are strictly limited to:
1. Missing or invalid JSON result.json.
2. Empty deliverable (missing/empty `result` or missing/empty required output_contract path).
3. Missing or mismatched `case_id` when case.json provides one.
4. Unreplaced placeholders (TODO, TBD, FIXME, lorem ipsum, placeholder, [insert...).

All schema, PRISMA conservation, RoB dimension, claim-link, excerpt-grounding,
conflict, and overclaim checks are emitted as advisory `warnings[]` (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_STAGES = {"title_abstract", "full_text"}
ALLOWED_RATINGS = {"low_risk", "moderate_concern", "high_risk", "unclear"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
OVERCLAIM_RE = re.compile(
    r"(?:all published studies worldwide|100% global literature completeness|exhaustive worldwide coverage)",
    re.I,
)
IGNORED_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache"}
FILE_EXT_RE = re.compile(r"\.(?:json|jsonl|md|txt|csv|tsv|pdf|png|html|bib|ris)$", re.I)


def discover_input_dir(explicit: str | None, case_json: str | None = None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() else None
    if case_json:
        cp = Path(case_json)
        if cp.exists():
            return cp.parent
    for cand in (Path("/input"), Path("/app/input"), Path("./input")):
        if cand.exists() and cand.is_dir():
            return cand
    cwd = Path.cwd()
    if (cwd / "case.json").exists() or (cwd / "task.md").exists():
        return cwd
    return None


def discover_case_json(explicit: str | None, input_dir: Path | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() and p.is_file() else None
    candidates: list[Path] = []
    if input_dir:
        candidates.append(input_dir / "case.json")
    candidates.extend([
        Path("/input/case.json"),
        Path("/app/input/case.json"),
        Path("./input/case.json"),
        Path("./case.json"),
    ])
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand
    return None


def discover_audit_json(explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() and p.is_file() else None
    for cand in (Path("/app/work/sr_audit.json"), Path("./work/sr_audit.json")):
        if cand.exists() and cand.is_file():
            return cand
    return None


def default_out_dir(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    if Path("/app").exists():
        return Path("/app/output")
    return Path("./output")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        is_cwd = input_dir.resolve() == Path.cwd().resolve()
        skip = IGNORED_DIRS | ({"work", "output", "skills"} if is_cwd else set())
        candidates = (
            sorted(p for p in input_dir.iterdir() if p.is_file())
            if is_cwd
            else sorted(p for p in input_dir.rglob("*") if p.is_file())
        )
        for p in candidates:
            if any(part in skip or part.startswith(".") for part in p.relative_to(input_dir).parts):
                continue
            if p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".bib", ".ris"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def check_output_contract(
    contract: Any,
    out_dir: Path,
    res: dict[str, Any],
    critical_errors: list[str],
    warnings: list[str],
) -> list[str]:
    checked: list[str] = []
    if not isinstance(contract, dict):
        return checked
    body = res.get("result") if isinstance(res.get("result"), dict) else {}

    for field_name, spec in contract.items():
        if field_name in ("files", "required_files", "paths") and isinstance(spec, list):
            for rel in spec:
                if isinstance(rel, str) and rel.strip():
                    checked.append(rel)
                    tf = out_dir / rel
                    if not tf.exists() or tf.stat().st_size == 0:
                        critical_errors.append(f"output_contract missing or empty file: {rel}")
            continue

        if isinstance(spec, str) and spec.strip():
            if "path" in field_name.lower() or "file" in field_name.lower() or FILE_EXT_RE.search(spec):
                checked.append(spec)
                tf = out_dir / spec
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing or empty file: {spec}")
            else:
                checked.append(field_name)
                if field_name not in res and field_name not in body:
                    warnings.append(f"output_contract declared field not found in result.json: {field_name}")
            continue

        if not isinstance(spec, dict):
            continue
        is_required = bool(spec.get("required", False))
        ftype = str(spec.get("type") or "").lower()
        fval = spec.get("value") or spec.get("path")
        checked.append(field_name)

        if ftype == "path" and fval:
            tf = out_dir / str(fval)
            if not tf.exists() or tf.stat().st_size == 0:
                if is_required:
                    critical_errors.append(f"output_contract missing or empty required path: {fval}")
                else:
                    warnings.append(f"output_contract optional path missing or empty: {fval}")
        elif is_required:
            present = (field_name in res and bool(res.get(field_name))) or (field_name in body and bool(body.get(field_name)))
            if not present:
                warnings.append(f"output_contract missing or empty required field: {field_name}")
    return checked


def validate(
    case_json_path: Path | None,
    audit_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            loaded = json.loads(case_json_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                case_data = loaded
            else:
                warnings.append(f"case.json at {case_json_path} is not a JSON object; ignoring contract")
        except (json.JSONDecodeError, OSError) as exc:
            warnings.append(f"Failed to parse case.json at {case_json_path}: {exc}")
    else:
        warnings.append("case.json not found; skipping case_id and output_contract enforcement")

    expected_case_id = str(case_data.get("case_id") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        critical_errors.append(f"Missing required {result_path}")
        return {
            "valid": False,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "out_dir": str(out_dir),
        }

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        critical_errors.append(f"Invalid JSON in result.json: {exc}")
        return {
            "valid": False,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "out_dir": str(out_dir),
        }

    if not isinstance(res, dict) or not res:
        critical_errors.append("result.json must be a non-empty JSON object")
        return {
            "valid": False,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "out_dir": str(out_dir),
        }

    # Critical Check 1: case_id match when case.json provides one
    if expected_case_id and res.get("case_id") != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # Critical Check 2: non-empty `result` deliverable
    raw_result = res.get("result")
    if raw_result is None or raw_result == {} or raw_result == [] or raw_result == "":
        critical_errors.append("Deliverable `result` field is missing or empty")

    # Critical Check 3: dynamic output_contract paths (non-path fields -> warnings)
    checked_contract = check_output_contract(contract, out_dir, res, critical_errors, warnings)

    # Critical Check 4: unreplaced placeholder ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    ph = PLACEHOLDER_RE.search(raw_dump)
    if ph:
        critical_errors.append(f"Output contains unreplaced placeholder text ({ph.group(0)!r})")

    # --- Advisory Diagnostics (never cause exit 1) ---
    for req_key in ("evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            warnings.append(f"Missing recommended top-level field '{req_key}' in result.json")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        warnings.append(f"Unexpected status {status!r}; recommended: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        warnings.append("status_reason should be a non-empty string")

    if OVERCLAIM_RE.search(raw_dump):
        warnings.append("Output appears to make an unverified global literature completeness claim")

    body = raw_result if isinstance(raw_result, dict) else {}
    if not isinstance(raw_result, dict) and raw_result is not None:
        warnings.append("result is not a JSON object; skipping structured SR sub-checks")

    # Advisory: Structured search strategy
    strat = body.get("search_strategy", [])
    if not isinstance(strat, list) or not strat:
        warnings.append("result.search_strategy is missing or empty")
    else:
        for i, q in enumerate(strat):
            if not isinstance(q, dict):
                warnings.append(f"search_strategy[{i}] should be an object")
                continue
            for req in ("query_id", "databases", "search_fields", "boolean_query", "time_window", "language_filter"):
                val = q.get(req)
                if not val or (isinstance(val, list) and len(val) == 0):
                    warnings.append(f"search_strategy[{i}] missing non-empty '{req}'")

    # Advisory: I/E criteria & PRISMA screening flow conservation
    ie = body.get("ie_criteria", {})
    inc_clauses = {str(c.get("clause_id")) for c in ie.get("inclusion", []) if isinstance(c, dict) and c.get("clause_id")} if isinstance(ie, dict) else set()
    exc_clauses = {str(c.get("clause_id")) for c in ie.get("exclusion", []) if isinstance(c, dict) and c.get("clause_id")} if isinstance(ie, dict) else set()
    all_clauses = inc_clauses | exc_clauses
    if not inc_clauses or not exc_clauses:
        warnings.append("result.ie_criteria should define non-empty inclusion and exclusion clause lists with clause_id")

    flow = body.get("screening_flow", {})
    req_flow = (
        "identified_raw",
        "duplicates_removed",
        "screened_title_abstract",
        "excluded_title_abstract",
        "fulltext_assessed",
        "excluded_fulltext",
        "included_count",
    )
    if not isinstance(flow, dict) or any(not isinstance(flow.get(k), int) or flow[k] < 0 for k in req_flow):
        warnings.append("screening_flow missing or contains non-integer/negative counts")
    else:
        if flow["screened_title_abstract"] != flow["identified_raw"] - flow["duplicates_removed"]:
            warnings.append("screening_flow mismatch: screened_title_abstract != identified_raw - duplicates_removed")
        if flow["fulltext_assessed"] != flow["screened_title_abstract"] - flow["excluded_title_abstract"]:
            warnings.append("screening_flow mismatch: fulltext_assessed != screened_title_abstract - excluded_title_abstract")
        if flow["included_count"] != flow["fulltext_assessed"] - flow["excluded_fulltext"]:
            warnings.append("screening_flow mismatch: included_count != fulltext_assessed - excluded_fulltext")

    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        try:
            audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
            aud_raw = audit_data.get("observed_screening_flow", {}).get("identified_raw")
            if isinstance(aud_raw, int) and aud_raw > 0 and isinstance(flow, dict) and flow.get("identified_raw") != aud_raw:
                warnings.append(f"screening_flow.identified_raw ({flow.get('identified_raw')}) != audited raw count ({aud_raw})")
        except (json.JSONDecodeError, OSError) as exc:
            warnings.append(f"Could not read audit JSON {audit_json_path}: {exc}")

    # Advisory: Excluded records clause attribution & parity
    excluded = body.get("excluded_records", [])
    if isinstance(excluded, list) and isinstance(flow, dict) and isinstance(flow.get("excluded_title_abstract"), int) and isinstance(flow.get("excluded_fulltext"), int):
        exp_exc = flow["excluded_title_abstract"] + flow["excluded_fulltext"]
        if len(excluded) != exp_exc:
            warnings.append(f"excluded_records count ({len(excluded)}) != excluded_title_abstract + excluded_fulltext ({exp_exc})")
        for i, rec in enumerate(excluded):
            if not isinstance(rec, dict):
                warnings.append(f"excluded_records[{i}] should be an object")
                continue
            if rec.get("decision_stage") not in ALLOWED_STAGES:
                warnings.append(f"excluded_records[{i}] unexpected decision_stage {rec.get('decision_stage')!r}")
            cid = str(rec.get("violated_clause_id", "")).strip()
            if not cid or (all_clauses and cid not in all_clauses):
                warnings.append(f"excluded_records[{i}] missing or undeclared violated_clause_id {cid!r}")
            for req in ("record_id", "exclusion_reason", "screener"):
                if not str(rec.get(req, "")).strip():
                    warnings.append(f"excluded_records[{i}] missing non-empty '{req}'")

    # Advisory: Included studies & multi-dimension quality appraisal
    included = body.get("included_studies", [])
    included_ids: set[str] = set()
    if isinstance(included, list):
        if isinstance(flow, dict) and isinstance(flow.get("included_count"), int) and len(included) != flow["included_count"]:
            warnings.append(f"included_studies count ({len(included)}) != screening_flow.included_count ({flow['included_count']})")
        for i, st in enumerate(included):
            if not isinstance(st, dict):
                warnings.append(f"included_studies[{i}] should be an object")
                continue
            rid = str(st.get("record_id", "")).strip()
            if not rid:
                warnings.append(f"included_studies[{i}] missing record_id")
            else:
                included_ids.add(rid)
            qa = st.get("quality_appraisal", {})
            dims = qa.get("dimensions") if isinstance(qa, dict) else None
            if not isinstance(dims, list) or len(dims) < 2:
                warnings.append(f"included_studies[{i}] quality_appraisal.dimensions should contain >= 2 explicit dimensions")
            else:
                for dj, d in enumerate(dims):
                    if not isinstance(d, dict) or d.get("rating") not in ALLOWED_RATINGS or not str(d.get("evidence_locator", "")).strip():
                        warnings.append(f"included_studies[{i}].dimensions[{dj}] missing valid rating or evidence_locator")
            if not isinstance(qa, dict) or not str(qa.get("overall_quality", "")).strip() or not str(qa.get("synthesis_weight_impact", "")).strip():
                warnings.append(f"included_studies[{i}] quality_appraisal missing overall_quality or synthesis_weight_impact")

    # Advisory: Synthesis claims linked to included studies + evidence grounding
    claims = body.get("synthesis_claims", [])
    if status in ("success", "partial") and (not isinstance(claims, list) or len(claims) == 0):
        warnings.append("synthesis_claims is empty when status is 'success' or 'partial'")
    if isinstance(claims, list):
        for i, cl in enumerate(claims):
            if not isinstance(cl, dict):
                warnings.append(f"synthesis_claims[{i}] should be an object")
                continue
            sids = cl.get("supporting_record_ids", [])
            if not isinstance(sids, list) or not sids:
                warnings.append(f"synthesis_claims[{i}] missing supporting_record_ids")
            elif included_ids and any(str(x) not in included_ids for x in sids):
                warnings.append(f"synthesis_claims[{i}] cites record_id not present in included_studies")
            if cl.get("claim_type") not in ("direct_source_fact", "bounded_inference", "cannot_determine"):
                warnings.append(f"synthesis_claims[{i}] unexpected claim_type {cl.get('claim_type')!r}")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        warnings.append("evidence is empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or (case_json_path.parent if case_json_path else None), audit_data)
    if isinstance(evidence, list):
        for i, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                warnings.append(f"evidence[{i}] should be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    warnings.append(f"evidence[{i}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{i}] verbatim_excerpt not matched verbatim in local input corpus")

    # Advisory: Unavailable full-text & conflict honesty
    if audit_data and audit_data.get("unavailable_fulltext_ids") and status == "success" and not res.get("uncertainties"):
        warnings.append("status is 'success' with empty uncertainties despite unavailable full-text records")
    if audit_data and audit_data.get("conflicting_evidence_candidates") and not body.get("conflicting_evidence"):
        warnings.append("audit detected conflicting_evidence_candidates, but result.conflicting_evidence is empty")

    return {
        "valid": len(critical_errors) == 0,
        "critical_errors": critical_errors,
        "warnings": warnings,
        "checked_output_contract": checked_contract,
        "case_id": res.get("case_id", ""),
        "out_dir": str(out_dir),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking validator for systematic literature review result.json (V2).")
    parser.add_argument("--input-dir", default="", help="Optional input dir (auto-discovers /input, /app/input, ./input, cwd)")
    parser.add_argument("--case-json", default="", help="Optional case.json path (tolerates missing case.json)")
    parser.add_argument("--audit-json", default="", help="Optional sr_audit.json path")
    parser.add_argument("--out-dir", default="", help="Optional output dir (defaults to /app/output or ./output)")
    parser.add_argument("--out", default="", help="Optional validation report JSON output path")
    args = parser.parse_args()

    input_dir = discover_input_dir(args.input_dir or None, args.case_json or None)
    case_json = discover_case_json(args.case_json or None, input_dir)
    if not args.input_dir and case_json is not None:
        input_dir = case_json.parent
    audit_json = discover_audit_json(args.audit_json or None)
    out_dir = default_out_dir(args.out_dir or None)

    rep = validate(case_json, audit_json, out_dir, input_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
