#!/usr/bin/env python3
"""
10-point deterministic validator for product-arena-05-64faa4a2
(Methods & Experiments Section Writing).

Checks:
1. case_id exact match
2. output_contract required files & fields
3. Top-level keys & status enum
4. Placeholder & boilerplate-cliche / fabricated-metric guardrails
5. Six-element structural completeness (steps, setup, parameters, datasets, baselines, repro/limitations)
6. Train / validation / test explicit separation
7. Parameter provenance & conflict-flag consistency against extracted facts
8. Concrete limitation requirement (no generic one-liner boilerplate)
9. Evidence verbatim_excerpt grounding in local corpus
10. Uncertainty & author_confirmation honesty when conflicts or gaps exist
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_PARAM_STATUS = {"verified_from_source", "conflict_detected", "missing_in_source", "needs_author_confirmation"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
GENERIC_LIMIT_RE = re.compile(
    r"^(?:future work will improve performance|there are some limitations|more experiments are needed|有待进一步研究|存在一定局限性)[.。!]?$",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus(input_dir: Path | None, extracted_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if extracted_data:
        chunks.append(json.dumps(extracted_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (
                ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".py", ".sh", ".log", ".txt", ".md", ".tex", ".csv", ".tsv"
            ):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    extracted_json_path: Path | None,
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
            ftype = spec.get("type")
            fval = spec.get("value")
            if ftype == "path" and fval:
                target_file = out_dir / str(fval)
                if not target_file.exists() or target_file.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {fval}")
            elif field_name not in res and field_name not in res.get("result", {}):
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

    # 4. Placeholder ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # 5. Six-element structural completeness
    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    req_result_keys = (
        "draft_section",
        "method_steps",
        "experimental_setup",
        "parameters",
        "datasets_and_splits",
        "baselines_and_controls",
        "reproducibility_and_limitations",
        "conflicts_and_gaps",
        "author_confirmation_items",
    )
    for rk in req_result_keys:
        if rk not in body:
            errors.append(f"result missing required section '{rk}'")

    draft = body.get("draft_section", {})
    if not isinstance(draft, dict) or not str(draft.get("text", "")).strip():
        errors.append("result.draft_section.text must be a non-empty string")
    if isinstance(draft, dict) and draft.get("output_file"):
        df = out_dir / str(draft["output_file"])
        if not df.exists() or df.stat().st_size == 0:
            errors.append(f"draft_section.output_file declared but missing or empty: {draft['output_file']}")

    steps = body.get("method_steps", [])
    if status in ("success", "partial") and (not isinstance(steps, list) or len(steps) == 0):
        errors.append("method_steps must be non-empty when status is 'success' or 'partial'")
    if isinstance(steps, list):
        for idx, st in enumerate(steps):
            if not isinstance(st, dict):
                errors.append(f"method_steps[{idx}] must be an object")
                continue
            for req in ("step_id", "operation", "inputs", "outputs", "stop_or_decision_condition", "source_locator"):
                if not str(st.get(req, "")).strip():
                    errors.append(f"method_steps[{idx}] missing non-empty '{req}'")

    # 6. Train / validation / test separation
    setup = body.get("experimental_setup", {})
    if isinstance(setup, dict):
        for split_k in ("train", "validation", "test", "environment", "seeds_and_repeats"):
            if split_k not in setup:
                errors.append(f"experimental_setup missing '{split_k}' (train/validation/test must be separated)")
    else:
        errors.append("experimental_setup must be an object")

    # 7. Parameter provenance & cross-check against extracted facts
    params = body.get("parameters", [])
    if isinstance(params, list):
        for idx, p in enumerate(params):
            if not isinstance(p, dict):
                errors.append(f"parameters[{idx}] must be an object")
                continue
            if p.get("verification_status") not in ALLOWED_PARAM_STATUS:
                errors.append(f"parameters[{idx}] invalid verification_status {p.get('verification_status')!r}")
            for req in ("name", "value", "target_component", "source_file", "locator"):
                if not str(p.get(req, "")).strip():
                    errors.append(f"parameters[{idx}] missing non-empty '{req}'")

    extracted_data: dict[str, Any] | None = None
    if extracted_json_path and extracted_json_path.exists():
        extracted_data = json.loads(extracted_json_path.read_text(encoding="utf-8"))
        ext_conflicts = extracted_data.get("conflicts", [])
        if ext_conflicts:
            out_conflicts = body.get("conflicts_and_gaps", [])
            out_confirms = body.get("author_confirmation_items", [])
            if not out_conflicts or not out_confirms:
                errors.append("Input materials contain cross-source parameter conflicts, yet conflicts_and_gaps or author_confirmation_items is empty")
            if status == "success":
                errors.append("status cannot be 'success' when unresolved cross-source parameter conflicts exist in input materials")
            # Ensure every conflicting parameter is flagged in parameters[] or conflicts_and_gaps[]
            reported_conflict_params = {str(c.get("parameter", "")).lower() for c in out_conflicts if isinstance(c, dict)}
            for ec in ext_conflicts:
                pname = str(ec.get("parameter", "")).lower()
                if pname and pname not in reported_conflict_params:
                    errors.append(f"Extracted conflict for parameter '{pname}' was dropped from result.conflicts_and_gaps")

    # 8. Concrete limitations check
    repro = body.get("reproducibility_and_limitations", {})
    if isinstance(repro, dict):
        lims = repro.get("limitations", [])
        if status in ("success", "partial") and (not isinstance(lims, list) or len(lims) == 0):
            errors.append("reproducibility_and_limitations.limitations must be non-empty")
        if isinstance(lims, list):
            for idx, lm in enumerate(lims):
                desc = lm.get("failure_scenario", "") if isinstance(lm, dict) else str(lm)
                if GENERIC_LIMIT_RE.match(desc.strip()):
                    errors.append(f"limitations[{idx}] is generic boilerplate without concrete failure scenario: {desc!r}")

    # 9. Evidence verbatim grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus(input_dir or case_json_path.parent, extracted_data)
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
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/extracted corpus")

    # 10. Uncertainty honesty when gaps exist
    unc = res.get("uncertainties", [])
    gaps = body.get("conflicts_and_gaps", [])
    if isinstance(gaps, list) and len(gaps) > 0 and status == "success" and (not isinstance(unc, list) or len(unc) == 0):
        errors.append("status cannot be 'success' with empty uncertainties when conflicts_and_gaps is non-empty")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate methods & experiments result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--extracted-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.extracted_json) if args.extracted_json else None,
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
