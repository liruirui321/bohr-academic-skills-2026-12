#!/usr/bin/env python3
"""
Deterministic output, contract-purity, and provenance validator for challenge-e7598a44.
Exits 1 ONLY on fatal contract/integrity/grounding failures; emits advisory V2 hints in warnings[].
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from search_common import discover_case_json, discover_input_dir, norm_cmp, write_json

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_COV_STATUS = {"supported", "conflicting_evidence", "partial_gap", "unsupported_in_snapshot"}
ALLOWED_STOP_REASONS = {
    "evidence_sufficient",
    "marginal_gain_exhausted",
    "manual_review_required",
    "snapshot_boundary_reached",
    "partial_coverage_with_gaps",
}
ALLOWED_EXEC_MODES = {"prerequisite", "parallel"}
TOP_LEVEL_KEYS = {"case_id", "status", "status_reason", "result", "evidence", "uncertainties"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_LIVE_RE = re.compile(
    r"(?:verified live database recall|100% global literature recall|human clinician signed off all subquestions)",
    re.I,
)


def collect_corpus_strings(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = [json.dumps(audit_data, ensure_ascii=False)] if audit_data else []
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml", ".ris", ".bib"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def _check_contract_and_sidecars(res: dict[str, Any], contract: Any, out_dir: Path, errors: list[str]) -> None:
    allowed_names = {"result.json"}
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if not isinstance(spec, dict):
                continue
            if spec.get("type") == "path":
                if fname in res or (spec.get("value") and str(spec["value"]) in res):
                    errors.append(f"output_contract path spec '{fname}' must not be copied as a top-level key in result.json")
                if spec.get("value"):
                    allowed_names.add(Path(str(spec["value"])).name)
                    if spec.get("required", False):
                        tf = out_dir / str(spec["value"])
                        if not tf.exists() or tf.stat().st_size == 0:
                            errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif spec.get("required", False) and fname not in res and fname not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {fname}")

    if extra_keys := sorted(set(res.keys()) - TOP_LEVEL_KEYS):
        errors.append(f"Non-symmetric top-level keys in result.json: {extra_keys}")
    for child in sorted(out_dir.iterdir()):
        if not child.name.startswith(".") and child.name not in allowed_names:
            errors.append(f"Unrequested sidecar in output dir: {child.name}")


def validate(case_json_path: Path, audit_json_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
    errors, warnings = [], []
    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}
    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    expected_case_id = case_data.get("case_id", "")

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}
    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    _check_contract_and_sidecars(res, case_data.get("output_contract", {}), out_dir, errors)

    for req in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req not in res:
            errors.append(f"Missing top-level field '{req}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty")

    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FALSE_LIVE_RE.search(raw_dump):
        errors.append("Output makes unverified live-recall or fabricated human sign-off claim")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    subqs, sq_ids = body.get("subquestions", []), set()
    if not isinstance(subqs, list) or not subqs:
        errors.append("subquestions must be a non-empty list")
    else:
        for idx, sq in enumerate(subqs):
            if not isinstance(sq, dict):
                errors.append(f"subquestions[{idx}] must be an object")
                continue
            sqid = str(sq.get("subquestion_id") or "")
            if not sqid or sqid in sq_ids:
                errors.append(f"subquestions[{idx}] missing or duplicate subquestion_id {sqid!r}")
            sq_ids.add(sqid)
            facets = sq.get("facets")
            if not isinstance(facets, dict) or not all(k in facets for k in ("object", "mechanism", "method", "time_window", "comparison", "evidence_requirement")):
                errors.append(f"subquestions[{idx}] ({sqid}) missing required 6-facet keys")

    qplan = body.get("query_plan", [])
    if not isinstance(qplan, list) or not qplan:
        errors.append("query_plan must be a non-empty list")
    else:
        for idx, qp in enumerate(qplan):
            if isinstance(qp, dict) and qp.get("execution_mode") not in ALLOWED_EXEC_MODES:
                errors.append(f"query_plan[{idx}] invalid execution_mode {qp.get('execution_mode')!r}")

    for idx, rnd in enumerate(body.get("iteration_rounds", []) or []):
        if isinstance(rnd, dict) and rnd.get("new_evidence_hits") == 0 and rnd.get("is_diminishing_return") is not True:
            errors.append(f"iteration_rounds[{idx}] with new_evidence_hits==0 must set is_diminishing_return=True")

    mat, gaps_present = body.get("subquestion_evidence_matrix", []), False
    if not isinstance(mat, list) or not mat:
        errors.append("subquestion_evidence_matrix must be non-empty")
    else:
        mat_ids = set()
        for idx, m in enumerate(mat):
            if not isinstance(m, dict):
                continue
            sqid = str(m.get("subquestion_id") or "")
            mat_ids.add(sqid)
            cs = m.get("coverage_status")
            if cs not in ALLOWED_COV_STATUS:
                errors.append(f"subquestion_evidence_matrix[{idx}] invalid coverage_status {cs!r}")
            if cs in ("conflicting_evidence", "partial_gap", "unsupported_in_snapshot"):
                gaps_present = True
            if cs == "supported" and not m.get("supporting_paper_ids"):
                errors.append(f"subquestion_evidence_matrix[{idx}] ({sqid}) marked 'supported' with empty supporting_paper_ids")
        if sq_ids and mat_ids != sq_ids:
            errors.append(f"subquestion_evidence_matrix IDs ({sorted(mat_ids)}) do not match subquestions ({sorted(sq_ids)})")

    stop = body.get("stopping_decision", {})
    if not isinstance(stop, dict) or stop.get("stop_reason") not in ALLOWED_STOP_REASONS:
        errors.append(f"stopping_decision.stop_reason invalid: {stop.get('stop_reason')!r}")
    elif (gaps_present or status == "partial") and stop.get("stop_reason") == "evidence_sufficient":
        errors.append("stopping_decision cannot claim 'evidence_sufficient' while gaps, conflicts, or partial status remain")

    bdec = body.get("boundary_declaration", {})
    if not isinstance(bdec, dict) or bdec.get("human_review_fabricated") is True:
        errors.append("boundary_declaration must set human_review_fabricated=False")

    audit_data = json.loads(audit_json_path.read_text(encoding="utf-8")) if (audit_json_path and audit_json_path.exists()) else None
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, audit_data)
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
                errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in local corpus")

    unc = res.get("uncertainties", [])
    if gaps_present and not unc and status == "success":
        errors.append("status cannot be 'success' with empty uncertainties when gaps or conflicts exist")
    if status == "success" and unc:
        errors.append("status='success' must have empty uncertainties[]")

    for v2_field in ("pico_decomposition", "question_facet_coverage_matrix", "record_facet_matrix"):
        if not body.get(v2_field):
            warnings.append(f"Advisory: V2 field '{v2_field}' absent in result")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate question-driven search result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--audit-json", default="")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    case_p = discover_case_json(args.case_json, args.input_dir)
    in_p = discover_input_dir(args.input_dir, case_p)
    rep = validate(case_p, Path(args.audit_json) if args.audit_json else None, Path(args.out_dir), in_p)
    if args.out:
        write_json(Path(args.out), rep)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
