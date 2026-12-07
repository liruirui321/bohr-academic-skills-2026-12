#!/usr/bin/env python3
"""
10-point deterministic validator for challenge-51977f9b (Systematic Literature Review).

Enforces case_id, output_contract, search strategy completeness, PRISMA flow conservation,
clause-level exclusion provenance, multi-dimension quality appraisal (blocking vague
"high quality" claims), claim-to-included-study linking, grounded verbatim excerpts,
conflict-evidence/uncertainty honesty, and placeholder/overclaim bans.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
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


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".bib", ".ris"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    audit_json_path: Path | None,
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
            if not isinstance(spec, dict):
                if field_name not in res:
                    warnings.append(f"output_contract optional field missing: {field_name}")
                continue
            ftype, fval = spec.get("type"), spec.get("value")
            is_req = bool(spec.get("required", False))
            if ftype == "path" and fval:
                tf = out_dir / str(fval)
                if not tf.exists() or tf.stat().st_size == 0:
                    if is_req:
                        errors.append(f"output_contract missing or empty file: {fval}")
                    else:
                        warnings.append(f"optional output_contract path missing: {fval}")
            elif is_req and field_name not in res and field_name not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {field_name}")

    # 3. Top-level keys & status enum
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            errors.append(f"Missing top-level field '{req_key}' in result.json")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder & overclaim ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if OVERCLAIM_RE.search(raw_dump):
        errors.append("Output makes unverified global completeness claim")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    # 5. Structured search strategy check
    strat = body.get("search_strategy", [])
    if not isinstance(strat, list) or not strat:
        errors.append("result.search_strategy must be a non-empty array")
    else:
        for i, q in enumerate(strat):
            if not isinstance(q, dict):
                errors.append(f"search_strategy[{i}] must be an object")
                continue
            for req in ("query_id", "databases", "search_fields", "boolean_query", "time_window", "language_filter"):
                val = q.get(req)
                if not val or (isinstance(val, list) and len(val) == 0):
                    errors.append(f"search_strategy[{i}] missing non-empty '{req}'")

    # 6. Locked I/E criteria & PRISMA screening flow conservation
    ie = body.get("ie_criteria", {})
    inc_clauses = {str(c.get("clause_id")) for c in ie.get("inclusion", []) if isinstance(c, dict) and c.get("clause_id")} if isinstance(ie, dict) else set()
    exc_clauses = {str(c.get("clause_id")) for c in ie.get("exclusion", []) if isinstance(c, dict) and c.get("clause_id")} if isinstance(ie, dict) else set()
    all_clauses = inc_clauses | exc_clauses
    if not inc_clauses or not exc_clauses:
        errors.append("result.ie_criteria must define non-empty inclusion and exclusion clause lists with clause_id")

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
        errors.append("screening_flow missing or contains non-integer/negative counts")
    else:
        if flow["screened_title_abstract"] != flow["identified_raw"] - flow["duplicates_removed"]:
            errors.append("screening_flow mismatch: screened_title_abstract != identified_raw - duplicates_removed")
        if flow["fulltext_assessed"] != flow["screened_title_abstract"] - flow["excluded_title_abstract"]:
            errors.append("screening_flow mismatch: fulltext_assessed != screened_title_abstract - excluded_title_abstract")
        if flow["included_count"] != flow["fulltext_assessed"] - flow["excluded_fulltext"]:
            errors.append("screening_flow mismatch: included_count != fulltext_assessed - excluded_fulltext")

    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        aud_raw = audit_data.get("observed_screening_flow", {}).get("identified_raw")
        if isinstance(aud_raw, int) and aud_raw > 0 and isinstance(flow, dict) and flow.get("identified_raw") != aud_raw:
            errors.append(f"screening_flow.identified_raw ({flow.get('identified_raw')}) != audited raw count ({aud_raw})")

    # 7. Excluded records clause attribution & count parity
    excluded = body.get("excluded_records", [])
    if isinstance(excluded, list) and isinstance(flow, dict) and isinstance(flow.get("excluded_title_abstract"), int):
        exp_exc = flow["excluded_title_abstract"] + flow["excluded_fulltext"]
        if len(excluded) != exp_exc:
            errors.append(f"excluded_records count ({len(excluded)}) != excluded_title_abstract + excluded_fulltext ({exp_exc})")
        for i, rec in enumerate(excluded):
            if not isinstance(rec, dict):
                errors.append(f"excluded_records[{i}] must be an object")
                continue
            if rec.get("decision_stage") not in ALLOWED_STAGES:
                errors.append(f"excluded_records[{i}] invalid decision_stage {rec.get('decision_stage')!r}")
            cid = str(rec.get("violated_clause_id", "")).strip()
            if not cid or (all_clauses and cid not in all_clauses):
                errors.append(f"excluded_records[{i}] missing or undeclared violated_clause_id {cid!r}")
            for req in ("record_id", "exclusion_reason", "screener"):
                if not str(rec.get(req, "")).strip():
                    errors.append(f"excluded_records[{i}] missing non-empty '{req}'")

    # 8. Included studies & multi-dimension quality appraisal
    included = body.get("included_studies", [])
    included_ids: set[str] = set()
    if isinstance(included, list) and isinstance(flow, dict) and isinstance(flow.get("included_count"), int):
        if len(included) != flow["included_count"]:
            errors.append(f"included_studies count ({len(included)}) != screening_flow.included_count ({flow['included_count']})")
        for i, st in enumerate(included):
            if not isinstance(st, dict):
                errors.append(f"included_studies[{i}] must be an object")
                continue
            rid = str(st.get("record_id", "")).strip()
            if not rid:
                errors.append(f"included_studies[{i}] missing record_id")
            else:
                included_ids.add(rid)
            qa = st.get("quality_appraisal", {})
            dims = qa.get("dimensions") if isinstance(qa, dict) else None
            if not isinstance(dims, list) or len(dims) < 2:
                errors.append(f"included_studies[{i}] quality_appraisal.dimensions must contain >= 2 explicit dimensions")
            else:
                for dj, d in enumerate(dims):
                    if not isinstance(d, dict) or d.get("rating") not in ALLOWED_RATINGS or not str(d.get("evidence_locator", "")).strip():
                        errors.append(f"included_studies[{i}].dimensions[{dj}] missing valid rating or evidence_locator")
            if not isinstance(qa, dict) or not str(qa.get("overall_quality", "")).strip() or not str(qa.get("synthesis_weight_impact", "")).strip():
                errors.append(f"included_studies[{i}] quality_appraisal missing overall_quality or synthesis_weight_impact")

    # 9. Synthesis claims linked to included studies + evidence verbatim grounding
    claims = body.get("synthesis_claims", [])
    if status in ("success", "partial") and included_ids and (not isinstance(claims, list) or len(claims) == 0):
        errors.append("synthesis_claims must be non-empty when status is 'success' or 'partial'")
    if isinstance(claims, list):
        for i, cl in enumerate(claims):
            if not isinstance(cl, dict):
                errors.append(f"synthesis_claims[{i}] must be an object")
                continue
            sids = cl.get("supporting_record_ids", [])
            if not isinstance(sids, list) or not sids:
                errors.append(f"synthesis_claims[{i}] missing supporting_record_ids")
            elif included_ids and any(str(x) not in included_ids for x in sids):
                errors.append(f"synthesis_claims[{i}] cites record_id not present in included_studies")
            if cl.get("claim_type") not in ("direct_source_fact", "bounded_inference", "cannot_determine"):
                errors.append(f"synthesis_claims[{i}] invalid claim_type {cl.get('claim_type')!r}")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, audit_data)
    if isinstance(evidence, list):
        for i, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{i}] must be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    errors.append(f"evidence[{i}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"evidence[{i}] verbatim_excerpt is not grounded in local input corpus")

    # 10. Unavailable fulltext / uncertainty honesty + PRISMA/GRADE structural sanity
    if audit_data and audit_data.get("unavailable_fulltext_ids") and status == "success" and not res.get("uncertainties"):
        errors.append("status cannot be 'success' with empty uncertainties when unavailable full-text records exist")
    pa = body.get("prisma_audit")
    if isinstance(pa, dict):
        ac = pa.get("arithmetic_checks", {})
        if isinstance(ac, dict) and ac.get("all_reconciled") is False:
            errors.append("prisma_audit.arithmetic_checks.all_reconciled is False")
    ga = body.get("grade_assessment")
    if isinstance(ga, dict) and ga.get("final_certainty") is not None:
        if ga.get("final_certainty") not in ("High", "Moderate", "Low", "Very Low"):
            errors.append(f"Invalid grade_assessment.final_certainty {ga.get('final_certainty')!r}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def resolve_existing(candidates: list[Path]) -> Path | None:
    for c in candidates:
        if c and c.exists():
            return c
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate systematic literature review result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--audit-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    aud_p = resolve_existing([Path(args.audit_json)] if args.audit_json else [Path("/app/work/sr_audit.json"), Path.cwd() / "work/sr_audit.json", Path.cwd() / "sr_audit.json"])
    out_dir = Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else Path.cwd() / "output")

    if not case_p:
        rep = {"valid": False, "errors": ["Missing case.json"], "warnings": []}
    else:
        rep = validate(
            case_p,
            aud_p,
            out_dir,
            Path(args.input_dir) if args.input_dir else None,
        )
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
