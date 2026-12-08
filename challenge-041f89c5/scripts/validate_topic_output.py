#!/usr/bin/env python3
"""Non-deadlocking V2 validator for challenge-041f89c5 (Topic Novelty & Feasibility)."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed", "unable_to_determine"}
ALLOWED_COMP = {"directly_comparable", "partially_comparable", "incomparable"}
ALLOWED_NOV_DIMS = {"method_innovation", "data_innovation", "scenario_transfer", "conclusion_revision"}
ALLOWED_NOV_VERDICTS = {"novel_within_local_corpus", "partially_covered_by_prior", "already_covered_by_prior", "cannot_determine_from_local_corpus"}
ALLOWED_PREREQ_STATUS = {"verified_in_input", "explicit_assumption", "missing_or_blocked"}
ALLOWED_FEAS = {"feasible_conditional", "partially_feasible", "blocked_or_infeasible", "cannot_determine"}
REQ_PREREQS = ("data", "compute", "experimental_setup", "time_window", "team_capability")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|EXAMPLE-NOT-A-TEST-CASE)\b|\[insert\b|<placeholder>", re.I)
GLOBAL_NOVELTY_RE = re.compile(r"(?:nobody has ever studied|first in human history|100% globally novel|no prior work exists anywhere)", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_case_json(explicit: str, input_dir: Path | None) -> Path | None:
    if explicit and Path(explicit).exists():
        return Path(explicit)
    for d in [x for x in (input_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials", Path.cwd()) if x and x.exists()]:
        for name in ("case.json", "input.json"):
            if (d / name).exists():
                return d / name
    return None


def collect_corpus_strings(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks = [json.dumps(audit_data, ensure_ascii=False)] if audit_data else []
    if input_dir and input_dir.exists() and input_dir.resolve() != Path.cwd().resolve():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(case_json_path: Path | None, audit_json_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []
    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warnings.append(f"Could not parse case.json: {exc}")
    else:
        warnings.append("case.json not found; skipping strict case_id/contract comparison.")

    expected_case_id = str(case_data.get("case_id", "") or "").strip()
    contract = case_data.get("output_contract", {})
    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "critical_errors": [f"Missing required {result_path}"], "errors": [f"Missing required {result_path}"], "warnings": warnings}
    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "critical_errors": [f"Invalid JSON in result.json: {exc}"], "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}
    if not isinstance(res, dict):
        return {"valid": False, "critical_errors": ["result.json must be an object"], "errors": ["result.json must be an object"], "warnings": warnings}

    if expected_case_id and str(res.get("case_id", "")).strip() != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    missing_fields, missing_files = [], []
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    (missing_files if spec.get("required", True) else warnings).append(str(spec["value"]) if spec.get("required", True) else f"Optional file missing: {spec['value']}")
            else:
                in_top = fname in res and res[fname] not in (None, "", [], {})
                in_nested = isinstance(res.get("result"), dict) and fname in res["result"]
                if not in_top and not in_nested:
                    missing_fields.append(fname)
                elif not in_top and in_nested:
                    warnings.append(f"output_contract field '{fname}' nested inside result.{fname}.")
    elif isinstance(contract, list):
        missing_fields.extend(f for f in contract if isinstance(f, str) and f not in res and not (isinstance(res.get("result"), dict) and f in res["result"]))

    critical_errors.extend(f"output_contract missing required field: {mf}" for mf in missing_fields)
    critical_errors.extend(f"output_contract missing or empty file: {mf}" for mf in missing_files)

    has_payload = any(bool(res.get(k)) for k in ("result", "deliverable", "question_formulation", "novelty_assessment"))
    if not has_payload and res.get("status") not in ("cannot_determine", "failed", "unable_to_determine"):
        critical_errors.append("Empty deliverable: result.json has no topic evaluation payload")
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        critical_errors.append("Output contains forbidden placeholder text")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}")
    if GLOBAL_NOVELTY_RE.search(raw_dump):
        warnings.append("Output makes unverified global novelty claim from bounded local corpus")

    body = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
    qf = body.get("question_formulation", {})
    if not isinstance(qf, dict):
        warnings.append("question_formulation should be an object")
    else:
        for req in ("target_subject", "key_variables", "comparison_baseline", "expected_claim", "falsification_condition"):
            if not qf.get(req):
                warnings.append(f"question_formulation missing '{req}'")

    pw = body.get("prior_work_matrix", [])
    pw_ids = {str(w.get("work_id", "")).strip() for w in (pw if isinstance(pw, list) else []) if isinstance(w, dict) and w.get("work_id")}
    for i, w in enumerate(pw if isinstance(pw, list) else []):
        if isinstance(w, dict):
            cs = w.get("comparability_status")
            if cs not in ALLOWED_COMP:
                warnings.append(f"prior_work_matrix[{i}] non-standard comparability_status {cs!r}")
            elif cs != "directly_comparable" and not str(w.get("incomparable_reason", "")).strip():
                warnings.append(f"prior_work_matrix[{i}] comparability_status={cs} missing incomparable_reason")

    for i, n in enumerate(body.get("novelty_assessment", []) if isinstance(body.get("novelty_assessment"), list) else []):
        if isinstance(n, dict):
            if n.get("novelty_dimension") not in ALLOWED_NOV_DIMS:
                warnings.append(f"novelty_assessment[{i}] non-standard novelty_dimension")
            if n.get("verdict") not in ALLOWED_NOV_VERDICTS:
                warnings.append(f"novelty_assessment[{i}] non-standard verdict")
            cids = n.get("closest_prior_work_ids", [])
            if pw_ids and isinstance(cids, list) and any(str(x) not in pw_ids for x in cids):
                warnings.append(f"novelty_assessment[{i}] cites unknown work_id in closest_prior_work_ids")

    fa = body.get("feasibility_audit", {})
    has_unverified = False
    if isinstance(fa, dict):
        if fa.get("overall_feasibility") not in ALLOWED_FEAS:
            warnings.append(f"feasibility_audit non-standard overall_feasibility {fa.get('overall_feasibility')!r}")
        prereqs = fa.get("prerequisites", {})
        if isinstance(prereqs, dict):
            for pk in REQ_PREREQS:
                item = prereqs.get(pk)
                if not isinstance(item, dict) or item.get("status") not in ALLOWED_PREREQ_STATUS:
                    warnings.append(f"feasibility_audit.prerequisites.{pk} missing valid status")
                elif item["status"] in ("explicit_assumption", "missing_or_blocked"):
                    has_unverified = True
        if fa.get("overall_feasibility") == "feasible_conditional" and not fa.get("failure_risks"):
            warnings.append("feasibility_audit.failure_risks should be non-empty")

    audit_data = None
    if audit_json_path and audit_json_path.exists():
        try:
            audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    corpus_norm = collect_corpus_strings(input_dir or (case_json_path.parent if case_json_path else None), audit_data)
    for i, ev in enumerate(res.get("evidence", []) if isinstance(res.get("evidence"), list) else []):
        if isinstance(ev, dict) and corpus_norm:
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{i}] verbatim_excerpt did not match local corpus verbatim")
    if has_unverified and not res.get("uncertainties"):
        warnings.append("uncertainties should be non-empty when feasibility relies on explicit assumptions or blocked prerequisites")

    return {
        "valid": len(critical_errors) == 0, "critical_errors": critical_errors, "errors": critical_errors, "warnings": warnings,
        "contract_summary": {"case_id_expected": expected_case_id, "case_id_actual": res.get("case_id"), "missing_contract_fields": missing_fields, "missing_contract_files": missing_files},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-deadlocking V2 validator for topic novelty & feasibility.")
    ap.add_argument("--case-json", default="")
    ap.add_argument("--audit-json", default="")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--input-dir", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = discover_case_json(args.case_json, in_dir)
    if not in_dir and case_path:
        in_dir = case_path.parent
    out_dir = Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else (Path.cwd() / "output"))
    aud_path = Path(args.audit_json) if args.audit_json else next((c for c in (Path("/app/work/topic_audit.json"), Path.cwd() / "work" / "topic_audit.json") if c.exists()), None)
    rep = validate(case_path, aud_path, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
