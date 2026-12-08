#!/usr/bin/env python3
"""
Non-deadlocking V2.2 validator for challenge-308a6fdc (Academic Paper Writing).
Critical errors (exit 1) ONLY on missing/invalid result.json, empty deliverable,
case_id mismatch, placeholder stubs, or missing required output_contract fields/files.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from check_fact_preservation import (  # noqa: E402
    CAUSAL_OVERCLAIM_RE,
    CITE_AY_RE,
    CITE_TEX_RE,
    DOI_RE,
    PLUS_MINUS_RE,
    STAT_CLAIM_NUM_RE,
    audit_cross_section_consistency,
    discover_case_json,
    norm_ws,
    resolve_app_path,
)

VALID_STATUS = {"success", "partial", "unable_to_determine", "cannot_determine", "refused", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|EXAMPLE-NOT-A-TEST-CASE)\b|\[insert\b|<placeholder>", re.IGNORECASE)
CONSTRUCTION_PREFIX_RE = re.compile(r"^(?:以下是|为您生成的|修改后正文[:：]|```)", re.IGNORECASE)


def iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_strings(v)


def validate(case_data: dict[str, Any], index_data: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []
    res_path = out_dir / "result.json"
    if not res_path.is_file():
        return {"valid": False, "critical_errors": [f"Missing required {res_path}"], "errors": [f"Missing required {res_path}"], "warnings": warnings}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "critical_errors": [f"Invalid JSON in result.json: {exc}"], "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}
    if not isinstance(res, dict):
        return {"valid": False, "critical_errors": ["result.json must be an object"], "errors": ["result.json must be an object"], "warnings": warnings}

    expected_cid = str(case_data.get("case_id") or "").strip()
    if expected_cid and str(res.get("case_id") or "").strip() != expected_cid:
        critical_errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res.get('case_id')!r}")

    missing_fields, missing_files = [], []
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                fp = out_dir / str(spec["value"])
                if not fp.is_file() or fp.stat().st_size == 0:
                    (missing_files if spec.get("required", True) else warnings).append(
                        str(spec["value"]) if spec.get("required", True) else f"Optional output_contract file missing: {spec['value']}"
                    )
            else:
                in_top = k in res and res[k] not in (None, "", [], {})
                in_nested = isinstance(res.get("result"), dict) and k in res["result"]
                if not in_top and not in_nested:
                    missing_fields.append(k)
                elif not in_top and in_nested:
                    warnings.append(f"output_contract field '{k}' nested inside result.{k}")
    elif isinstance(contract, list):
        for k in contract:
            if isinstance(k, str) and k not in res and not (isinstance(res.get("result"), dict) and k in res["result"]):
                missing_fields.append(k)

    critical_errors.extend(f"output_contract missing required field: {mf}" for mf in missing_fields)
    critical_errors.extend(f"output_contract missing/empty file: {mf}" for mf in missing_files)

    status_obj = res.get("status")
    status_code = status_obj.get("code", "") if isinstance(status_obj, dict) else str(status_obj or "")
    deliv = res.get("deliverable")
    text = str(deliv.get("text") or "").strip() if isinstance(deliv, dict) else (deliv.strip() if isinstance(deliv, str) else str((res.get("result") or {}).get("text") or "").strip() if isinstance(res.get("result"), dict) else "")
    if not text and status_code not in ("unable_to_determine", "cannot_determine", "refused", "failed"):
        critical_errors.append("Empty deliverable: result.json contains no manuscript text")
    if any(PLACEHOLDER_RE.search(s) for s in iter_strings(res)):
        critical_errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum)")

    for key in ("deliverable", "preserved_facts", "evidence_map", "change_log", "status", "uncertainties"):
        if key not in res:
            warnings.append(f"Recommended top-level field '{key}' missing")
    if status_code not in VALID_STATUS:
        warnings.append(f"Non-standard status code {status_code!r}")
    if status_code in ("success", "partial") and len(text) < 80:
        warnings.append(f"Deliverable text is short ({len(text)} chars); verify it is not an outline stub")
    if CONSTRUCTION_PREFIX_RE.match(text):
        warnings.append("Deliverable text starts with chat/construction wrapper")

    if status_code in ("success", "partial") and text and index_data:
        fact_reg = index_data.get("fact_registry") or {}
        allowed_raw = set(fact_reg.get("raw_numbers") or [])
        allowed_dois = {d.lower() for d in (fact_reg.get("dois") or [])} | {str(b["doi"]).lower() for b in (index_data.get("bib_entries") or []) if b.get("doi")}
        if allowed_raw:
            for m in STAT_CLAIM_NUM_RE.finditer(text):
                if (m.group(1) or m.group(2)) not in allowed_raw:
                    warnings.append(f"Ungrounded numeric/unit claim '{m.group(0).strip()}' absent from indexed materials")
        for doi in DOI_RE.findall(text):
            if doi.lower() not in allowed_dois:
                warnings.append(f"Unverified DOI '{doi}' absent from input materials")
        bib_keys = {str(b.get("key") or "") for b in (index_data.get("bib_entries") or []) if b.get("key")}
        if bib_keys:
            for m in CITE_TEX_RE.finditer(text):
                for k in (x.strip() for x in m.group(1).split(",") if x.strip()):
                    if k not in bib_keys:
                        warnings.append(f"Citation key '\\cite{{{k}}}' missing from bibliography materials")
        inline_case = [str(case_data[k]) for k in ("draft", "manuscript", "context") if isinstance(case_data.get(k), str)]
        if isinstance(case_data.get("source"), dict):
            inline_case.append(json.dumps(case_data["source"], ensure_ascii=False))
        mat_corpus = " ".join([*(b.get("text", "") for m in index_data.get("materials", []) for b in m.get("blocks", [])), *inline_case])
        mat_low = mat_corpus.lower()
        for m in CITE_AY_RE.finditer(text):
            ay = re.match(r"([A-Z][A-Za-z\-']+)[^0-9]*(\d{4})", m.group(1))
            if ay and mat_low and (ay.group(1).lower() not in mat_low or ay.group(2) not in mat_low):
                warnings.append(f"Unverified author-year citation '({m.group(1)})' absent from input materials")
        for pm in PLUS_MINUS_RE.findall(text):
            if mat_corpus and norm_ws(pm) not in norm_ws(mat_corpus):
                warnings.append(f"Plus-minus value '{pm}' not matched verbatim in indexed materials")
        norm_text = norm_ws(text)
        for idx, sp in enumerate(index_data.get("locked_spans") or [], 1):
            if norm_ws(sp) not in norm_text:
                warnings.append(f"Locked span #{idx} was modified or dropped")
        if index_data.get("observational_design_detected") and CAUSAL_OVERCLAIM_RE.search(text):
            warnings.append("Causal overclaim detected despite observational/correlational study design")
        mat_ids = {m.get("material_id") for m in index_data.get("materials", [])}
        for i, item in enumerate(res.get("evidence_map") or []):
            if isinstance(item, dict) and mat_ids and item.get("material_id") not in mat_ids and item.get("material_id") not in ("case.json", "task.md"):
                warnings.append(f"evidence_map[{i}] references unknown material_id {item.get('material_id')!r}")
        if index_data.get("conflicts_and_gaps", {}).get("conflicts") and status_code == "success" and not res.get("uncertainties"):
            warnings.append("Material conflicts exist in input; status='success' with empty uncertainties is discouraged")

    cs_mismatches = audit_cross_section_consistency(text)["cross_section_mismatches"] if text else []
    warnings.extend(f"Cross-section numeric inconsistency: {mm['detail']}" for mm in cs_mismatches)
    return {
        "valid": not critical_errors, "case_id": res.get("case_id"), "status_code": status_code,
        "critical_errors": critical_errors, "errors": critical_errors, "warnings": warnings,
        "cross_section_mismatches": cs_mismatches,
        "contract_summary": {"case_id_expected": expected_cid, "case_id_actual": res.get("case_id"), "missing_contract_fields": missing_fields, "missing_contract_files": missing_files},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-deadlocking V2.2 validator for challenge-308a6fdc result.json")
    ap.add_argument("--case-json", default="")
    ap.add_argument("--index", default="")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    case_p = discover_case_json(args.case_json)
    case_data = json.loads(case_p.read_text(encoding="utf-8")) if case_p else {}
    idx_p = Path(args.index) if args.index and Path(args.index).is_file() else next((c for c in (Path("/app/work/material_index.json"), Path.cwd() / "work" / "material_index.json") if c.is_file()), None)
    index_data = json.loads(idx_p.read_text(encoding="utf-8")) if idx_p else {}
    out_dir = Path(args.out_dir) if args.out_dir else resolve_app_path("/app/output", Path("output"))

    rep = validate(case_data, index_data, out_dir)
    if args.report:
        rp = resolve_app_path(args.report, Path("work/validation_report.json"))
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
