#!/usr/bin/env python3
"""Zero-deadlock validator for challenge-7c37626c (Formula Parsing & Mathematical Reasoning)."""

from __future__ import annotations
import argparse, json, re
from pathlib import Path
from typing import Any
from math_common import discover_case_json, discover_out_dir, discover_work_file, load_json_safe, norm_cmp, write_json

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
ALLOWED_DEF_SRC = {"text_explicit", "context_inferred", "unreported"}


def validate(case_json_path: Path | None, extracted_json_path: Path | None, out_dir: Path) -> dict[str, Any]:
    errors, warnings, case_data = [], [], {}
    if case_json_path and case_json_path.exists():
        raw_c, cerr = load_json_safe(case_json_path)
        if cerr or not isinstance(raw_c, dict): warnings.append(f"Could not parse case.json ({case_json_path}): {cerr or 'non-object root'}")
        else: case_data = raw_c
    else: warnings.append("No case.json found; skipping case_id and output_contract file checks.")

    expected_case_id, contract = str(case_data.get("case_id") or ""), case_data.get("output_contract", {})
    res, rerr = load_json_safe(out_dir / "result.json")
    if rerr: return {"valid": False, "errors": [rerr], "warnings": warnings}
    if not isinstance(res, dict) or not res: return {"valid": False, "errors": ["result.json must be a non-empty JSON object"], "warnings": warnings}
    if expected_case_id and res.get("case_id") != expected_case_id: errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    if isinstance(contract, dict):
        for spec in contract.values():
            if isinstance(spec, dict) and spec.get("required") and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0: errors.append(f"output_contract missing or empty file: {spec['value']}")
    if not (bool(res.get("result")) or bool(res.get("claims")) or bool(res.get("evidence"))): errors.append("result.json deliverable is empty (missing result, claims, and evidence)")
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)): errors.append("Output contains unreplaced placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")
    if not res.get("status"): warnings.append("Missing top-level 'status' field.")
    if "uncertainties" not in res: warnings.append("Missing top-level 'uncertainties' field.")

    extracted_missing, corpus_text = False, ""
    if extracted_json_path and extracted_json_path.exists():
        edata, eerr = load_json_safe(extracted_json_path)
        if isinstance(edata, dict):
            extracted_missing = bool(edata.get("missing_math_branch", False))
            corpus_text = norm_cmp(" ".join(p.get("text", "") for p in edata.get("paragraphs", [])) + " " + " ".join(f.get("latex", "") for f in edata.get("formulas", [])))
        elif eerr: warnings.append(f"Advisory extracted_json read warning: {eerr}")

    body = res.get("result") if isinstance(res.get("result"), dict) else {}
    if extracted_missing and str(res.get("status")) in ("success", "answered"): warnings.append("missing_math_branch=true in extracted source; prefer status='partial' or 'insufficient_evidence'.")
    for idx, f in enumerate(body.get("formulas", []) if isinstance(body.get("formulas"), list) else []):
        if isinstance(f, dict) and f.get("brace_balanced") is False: warnings.append(f"formulas[{idx}] ({f.get('formula_id')}) has unbalanced LaTeX braces")
    for idx, v in enumerate(body.get("variable_table", []) if isinstance(body.get("variable_table"), list) else []):
        if isinstance(v, dict):
            if (ds := v.get("definition_source")) and ds not in ALLOWED_DEF_SRC: warnings.append(f"variable_table[{idx}] non-standard definition_source {ds!r}")
            if ds == "text_explicit" and corpus_text and len(norm_cmp(ex := str(v.get("verbatim_excerpt", "")))) >= 8 and norm_cmp(ex) not in corpus_text: warnings.append(f"variable_table[{idx}] excerpt not exact substring in source")
    for idx, nc in enumerate(body.get("numerical_checks", []) if isinstance(body.get("numerical_checks"), list) else []):
        if isinstance(nc, dict) and nc.get("verification_status") == "verified_match" and isinstance(b := nc.get("variable_bindings"), dict) and any(val is None for val in b.values()):
            warnings.append(f"numerical_checks[{idx}] claims verified_match with null variable binding")
    if str(res.get("status")) in ("success", "answered") and (
        any(isinstance(c, dict) and c.get("verification_status") in {"mismatch_detected", "dimensional_mismatch", "non_finite_or_domain_error", "parse_error"} for c in (body.get("numerical_checks") or []))
        or any(isinstance(d, dict) and d.get("audit_status") in {"sign_flip_detected", "factor_conservation_error", "term_or_algebraic_error"} for d in (body.get("derivation_steps") or []))
        or any(isinstance(lc, dict) and lc.get("limit_status") == "limit_mismatch" for lc in (body.get("limit_checks") or []))
        or any(isinstance(sc, dict) and sc.get("symbolic_status") in ("not_equivalent", "parse_error") for sc in (body.get("symbolic_checks") or []))
    ): errors.append("Dishonest status='success' while checks contain failing, non-finite, or dimensional errors")
    contract_str = json.dumps(contract, ensure_ascii=False).lower()
    if out_dir.is_dir():
        for p in sorted(out_dir.iterdir()):
            if p.is_file() and not p.name.startswith(".") and p.name != "result.json" and p.name.lower() not in contract_str: warnings.append(f"Unrequested sidecar in out_dir ({p.name}); keep scratch artifacts in /app/work/")
    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Zero-deadlock validator for Math Formula skill.")
    ap.add_argument("--case-json", type=Path, default=None)
    ap.add_argument("--extracted-json", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    report = validate(discover_case_json(args.case_json), discover_work_file(args.extracted_json, "formulas_extracted.json"), discover_out_dir(args.out_dir))
    if args.out:
        write_json(args.out, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
