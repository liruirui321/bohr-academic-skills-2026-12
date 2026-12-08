#!/usr/bin/env python3
"""
Zero-deadlock validator for challenge-7c37626c (Formula Parsing & Mathematical Reasoning, V2).

Exits 1 ONLY on fatal structural failures:
  1. Missing or invalid JSON in result.json
  2. Empty deliverable (empty result & empty claims/evidence, or missing required output_contract path)
  3. Wrong case_id when case.json has a non-empty case_id
  4. Unreplaced placeholder strings (TODO/TBD/FIXME/lorem ipsum/placeholder)

All missing-branch, LaTeX brace balance, variable provenance, derivation assumption,
and zero-fill checks are reported as advisory JSON warnings (exit 0).
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
ALLOWED_DEF_SRC = {"text_explicit", "context_inferred", "unreported"}


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_case_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")):
        if cand.exists():
            return cand
    return None


def discover_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    for cand in (Path("/app/output"), Path("output")):
        if (cand / "result.json").exists():
            return cand
    if Path("/app/output").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK)):
        return Path("/app/output")
    return Path("output")


def discover_extracted_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/app/work/formulas_extracted.json"), Path("work/formulas_extracted.json")):
        if cand.exists():
            return cand
    return None


def validate(case_json_path: Path | None, extracted_json_path: Path | None, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except Exception as exc:
            warnings.append(f"Could not parse case.json ({case_json_path}): {exc}")
    else:
        warnings.append("No case.json found; skipping case_id and output_contract file checks.")

    expected_case_id = str(case_data.get("case_id") or "")
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    if not isinstance(res, dict) or not res:
        return {"valid": False, "errors": ["result.json must be a non-empty JSON object"], "warnings": warnings}

    # Fatal 1: case_id exact match when present
    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # Fatal 2: non-empty deliverable & required output_contract paths
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required") and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")

    if not (bool(res.get("result")) or bool(res.get("claims")) or bool(res.get("evidence"))):
        errors.append("result.json deliverable is empty (missing result, claims, and evidence)")

    # Fatal 3: unreplaced placeholders
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains unreplaced placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # Advisory checks (exit 0)
    if not res.get("status"):
        warnings.append("Missing top-level 'status' field.")
    if "uncertainties" not in res:
        warnings.append("Missing top-level 'uncertainties' field.")

    extracted_missing = False
    corpus_text = ""
    if extracted_json_path and extracted_json_path.exists():
        try:
            edata = json.loads(extracted_json_path.read_text(encoding="utf-8"))
            extracted_missing = bool(edata.get("missing_math_branch", False))
            corpus_text = norm_cmp(
                " ".join(p.get("text", "") for p in edata.get("paragraphs", []))
                + " "
                + " ".join(f.get("latex", "") for f in edata.get("formulas", []))
            )
        except Exception as exc:
            warnings.append(f"Advisory extracted_json read warning: {exc}")

    body = res.get("result") if isinstance(res.get("result"), dict) else {}
    if extracted_missing and str(res.get("status")) in ("success", "answered"):
        warnings.append("missing_math_branch=true in extracted source; prefer status='partial' or 'insufficient_evidence'.")
    for idx, f in enumerate(body.get("formulas", []) if isinstance(body.get("formulas"), list) else []):
        if isinstance(f, dict) and f.get("brace_balanced") is False:
            warnings.append(f"formulas[{idx}] ({f.get('formula_id')}) has unbalanced LaTeX braces")
    for idx, v in enumerate(body.get("variable_table", []) if isinstance(body.get("variable_table"), list) else []):
        if isinstance(v, dict):
            ds = v.get("definition_source")
            if ds and ds not in ALLOWED_DEF_SRC:
                warnings.append(f"variable_table[{idx}] non-standard definition_source {ds!r}")
            if ds == "text_explicit" and corpus_text:
                ex = str(v.get("verbatim_excerpt", ""))
                if len(norm_cmp(ex)) >= 8 and norm_cmp(ex) not in corpus_text:
                    warnings.append(f"variable_table[{idx}] excerpt not exact substring in source")
    for idx, nc in enumerate(body.get("numerical_checks", []) if isinstance(body.get("numerical_checks"), list) else []):
        if isinstance(nc, dict) and nc.get("verification_status") == "verified_match":
            bindings = nc.get("variable_bindings") or {}
            if isinstance(bindings, dict) and any(val is None for val in bindings.values()):
                warnings.append(f"numerical_checks[{idx}] claims verified_match with null variable binding")

    contract_str = json.dumps(contract, ensure_ascii=False).lower()
    for p in out_dir.iterdir():
        if p.is_file() and p.name != "result.json" and p.name.lower() not in contract_str:
            warnings.append(f"Unrequested sidecar in out_dir ({p.name}); keep scratch artifacts in /app/work/")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-deadlock validator for Math Formula skill (V2).")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--extracted-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    case_p = discover_case_json(args.case_json)
    out_dir = discover_out_dir(args.out_dir)
    ext_p = discover_extracted_json(args.extracted_json)

    report = validate(case_p, ext_p, out_dir)
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
