#!/usr/bin/env python3
"""
10-point deterministic validator for challenge-041f89c5 (Topic Novelty & Feasibility).

Checks case_id, output_contract, 5-part falsifiable question completeness, prior-work
comparability matrix, granular novelty dimension & bounded verdict (banning global
"nobody has ever studied this" claims from local non-retrieval), 5-prerequisite
feasibility provenance (verified_in_input vs explicit_assumption vs missing_or_blocked),
conflicting evidence transparency, grounded verbatim excerpts, and placeholders.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_COMP = {"directly_comparable", "partially_comparable", "incomparable"}
ALLOWED_NOV_DIMS = {"method_innovation", "data_innovation", "scenario_transfer", "conclusion_revision"}
ALLOWED_NOV_VERDICTS = {
    "novel_within_local_corpus",
    "partially_covered_by_prior",
    "already_covered_by_prior",
    "cannot_determine_from_local_corpus",
}
ALLOWED_PREREQ_STATUS = {"verified_in_input", "explicit_assumption", "missing_or_blocked"}
ALLOWED_FEAS = {"feasible_conditional", "partially_feasible", "blocked_or_infeasible", "cannot_determine"}
REQ_PREREQS = ("data", "compute", "experimental_setup", "time_window", "team_capability")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
GLOBAL_NOVELTY_RE = re.compile(
    r"(?:nobody has ever studied|first in human history|100% globally novel|no prior work exists anywhere)",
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
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv"):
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

    # 1. case_id & output_contract
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fname not in res and fname not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {fname}")

    # 2. Top-level fields & status
    for rk in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if rk not in res:
            errors.append(f"Missing top-level field '{rk}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty")

    # 3. Placeholder & global-novelty overclaim ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if GLOBAL_NOVELTY_RE.search(raw_dump):
        errors.append("Output makes unverified global novelty claim from bounded local corpus")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    # 4. Falsifiable 5-part question formulation
    qf = body.get("question_formulation", {})
    if not isinstance(qf, dict):
        errors.append("question_formulation must be an object")
    else:
        for req in ("target_subject", "key_variables", "comparison_baseline", "expected_claim", "falsification_condition"):
            val = qf.get(req)
            if not val or (isinstance(val, str) and not val.strip()):
                errors.append(f"question_formulation missing non-empty '{req}'")

    # 5. Prior work comparability matrix
    pw = body.get("prior_work_matrix", [])
    pw_ids: set[str] = set()
    if not isinstance(pw, list) or not pw:
        errors.append("prior_work_matrix must be a non-empty array")
    else:
        for i, w in enumerate(pw):
            if not isinstance(w, dict):
                errors.append(f"prior_work_matrix[{i}] must be an object")
                continue
            wid = str(w.get("work_id", "")).strip()
            if wid:
                pw_ids.add(wid)
            for req in ("work_id", "task", "method", "dataset", "evaluation_metric", "key_finding"):
                if not str(w.get(req, "")).strip():
                    errors.append(f"prior_work_matrix[{i}] missing '{req}'")
            cs = w.get("comparability_status")
            if cs not in ALLOWED_COMP:
                errors.append(f"prior_work_matrix[{i}] invalid comparability_status {cs!r}")
            elif cs != "directly_comparable" and not str(w.get("incomparable_reason", "")).strip():
                errors.append(f"prior_work_matrix[{i}] comparability_status={cs} requires incomparable_reason")

    # 6. Novelty assessment bounds
    nov = body.get("novelty_assessment", [])
    if not isinstance(nov, list) or not nov:
        errors.append("novelty_assessment must be a non-empty array")
    else:
        for i, n in enumerate(nov):
            if not isinstance(n, dict):
                errors.append(f"novelty_assessment[{i}] must be an object")
                continue
            if n.get("novelty_dimension") not in ALLOWED_NOV_DIMS:
                errors.append(f"novelty_assessment[{i}] invalid novelty_dimension {n.get('novelty_dimension')!r}")
            if n.get("verdict") not in ALLOWED_NOV_VERDICTS:
                errors.append(f"novelty_assessment[{i}] invalid verdict {n.get('verdict')!r}")
            cids = n.get("closest_prior_work_ids", [])
            if not isinstance(cids, list) or not cids:
                errors.append(f"novelty_assessment[{i}] must cite closest_prior_work_ids[]")
            elif pw_ids and any(str(x) not in pw_ids for x in cids):
                errors.append(f"novelty_assessment[{i}] cites unknown work_id in closest_prior_work_ids")
            if not str(n.get("boundary_rationale", "")).strip():
                errors.append(f"novelty_assessment[{i}] missing boundary_rationale")

    # 7. Conditional feasibility audit (5 prerequisites + tags)
    fa = body.get("feasibility_audit", {})
    has_unverified_or_blocked = False
    if not isinstance(fa, dict):
        errors.append("feasibility_audit must be an object")
    else:
        if fa.get("overall_feasibility") not in ALLOWED_FEAS:
            errors.append(f"feasibility_audit invalid overall_feasibility {fa.get('overall_feasibility')!r}")
        prereqs = fa.get("prerequisites", {})
        if not isinstance(prereqs, dict):
            errors.append("feasibility_audit.prerequisites must be an object")
        else:
            for pk in REQ_PREREQS:
                item = prereqs.get(pk)
                if not isinstance(item, dict) or item.get("status") not in ALLOWED_PREREQ_STATUS:
                    errors.append(f"feasibility_audit.prerequisites.{pk} missing valid status")
                else:
                    if item["status"] in ("explicit_assumption", "missing_or_blocked"):
                        has_unverified_or_blocked = True
                    if not str(item.get("detail", "")).strip():
                        errors.append(f"feasibility_audit.prerequisites.{pk} missing detail")
        if fa.get("overall_feasibility") == "feasible_conditional" and not fa.get("failure_risks"):
            errors.append("feasibility_audit.failure_risks must be non-empty")

    # 8. Conflicting evidence presence check (structural)
    if not isinstance(body.get("conflicting_evidence"), list):
        errors.append("result.conflicting_evidence must be an array")

    # 9. Evidence grounding
    audit_data = json.loads(audit_json_path.read_text(encoding="utf-8")) if (audit_json_path and audit_json_path.exists()) else None
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, audit_data)
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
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
                errors.append(f"evidence[{i}] verbatim_excerpt not grounded in local corpus")

    # 10. Uncertainties honesty when assumptions/blocked prereqs exist
    if has_unverified_or_blocked and not res.get("uncertainties"):
        errors.append("uncertainties cannot be empty when feasibility relies on explicit assumptions or blocked prerequisites")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate topic novelty & feasibility result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--audit-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.audit_json) if args.audit_json else None,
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
