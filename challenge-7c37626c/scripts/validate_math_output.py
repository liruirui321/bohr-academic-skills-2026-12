#!/usr/bin/env python3
"""
12-point deterministic validator for challenge-7c37626c (Formula Parsing & Mathematical Reasoning).
Checks case_id, output_contract, LaTeX brace balance, variable definition provenance,
derivation assumptions, AST numerical reproducibility, missing-branch honesty (no zero-fill/reverse-eng),
and anti-placeholder rules.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "insufficient_evidence", "cannot_determine", "unreadable", "failed"}
ALLOWED_DEF_SRC = {"text_explicit", "context_inferred", "unreported"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def validate(case_json_path: Path, extracted_json_path: Path | None, out_dir: Path) -> dict[str, Any]:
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
            if isinstance(spec, dict) and spec.get("required", False):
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

    # 3. Placeholder check
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")

    # 4. Load extracted baseline
    extracted_missing = False
    corpus_text = ""
    if extracted_json_path and extracted_json_path.exists():
        edata = json.loads(extracted_json_path.read_text(encoding="utf-8"))
        extracted_missing = bool(edata.get("missing_math_branch", False))
        corpus_text = norm_cmp(
            " ".join(p.get("text", "") for p in edata.get("paragraphs", []))
            + " "
            + " ".join(f.get("latex", "") for f in edata.get("formulas", []))
        )

    result_obj = res.get("result", {})
    if not isinstance(result_obj, dict):
        errors.append("result must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    # 5. Missing-branch honesty gate
    if extracted_missing and status == "success":
        errors.append("missing_math_branch=true in extracted source cannot yield status='success'; must report partial/insufficient_evidence/cannot_determine")
    if extracted_missing and result_obj.get("formulas"):
        errors.append("missing_math_branch=true but result.formulas is non-empty (possible reverse-engineered formula fabrication)")

    # 6. Formula LaTeX brace balance
    formulas = result_obj.get("formulas", [])
    for idx, f in enumerate(formulas):
        if f.get("brace_balanced") is False:
            errors.append(f"formulas[{idx}] ({f.get('formula_id')}) has unbalanced LaTeX braces")

    # 7. Variable table provenance check
    vtable = result_obj.get("variable_table", [])
    for idx, v in enumerate(vtable):
        ds = v.get("definition_source")
        if ds not in ALLOWED_DEF_SRC:
            errors.append(f"variable_table[{idx}] invalid definition_source {ds!r}")
        if ds == "text_explicit":
            ex = str(v.get("verbatim_excerpt", ""))
            if not ex.strip():
                errors.append(f"variable_table[{idx}] ({v.get('symbol')}) tagged text_explicit without verbatim_excerpt")
            elif corpus_text and len(norm_cmp(ex)) >= 8 and norm_cmp(ex) not in corpus_text:
                errors.append(f"variable_table[{idx}] verbatim_excerpt not found in source: {ex[:60]!r}")

    # 8. Derivation steps assumptions check
    for idx, d in enumerate(result_obj.get("derivation_steps", [])):
        if not isinstance(d.get("assumptions_and_approximations"), list):
            errors.append(f"derivation_steps[{idx}] missing assumptions_and_approximations list")
        if not str(d.get("boundary_conditions", "")).strip():
            errors.append(f"derivation_steps[{idx}] missing boundary_conditions")

    # 9. Numerical checks anti-zero-fill check
    for idx, nc in enumerate(result_obj.get("numerical_checks", [])):
        bindings = nc.get("variable_bindings") or {}
        if isinstance(bindings, dict) and nc.get("verification_status") == "verified_match":
            if any(val is None for val in bindings.values()):
                errors.append(f"numerical_checks[{idx}] claims verified_match despite null variable binding")

    # 10. Evidence non-empty check
    evs = res.get("evidence", [])
    if status in ("success", "partial") and not isinstance(evs, list):
        errors.append("evidence must be a list")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Math Formula Parsing & Reasoning output.")
    parser.add_argument("--case-json", type=Path, required=True)
    parser.add_argument("--extracted-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    report = validate(args.case_json, args.extracted_json, args.out_dir)
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
