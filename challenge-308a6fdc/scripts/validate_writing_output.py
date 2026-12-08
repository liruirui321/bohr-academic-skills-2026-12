#!/usr/bin/env python3
"""
Non-deadlocking V2 validator for challenge-308a6fdc (Writing 01: Academic Paper Writing).

Critical errors (exit 1) ONLY on:
  - missing/invalid result.json
  - empty deliverable / manuscript text
  - case_id mismatch when present in live case.json
  - unreplaced placeholder tokens (TODO/TBD/FIXME/lorem ipsum/EXAMPLE-NOT-A-TEST-CASE)
  - missing required output_contract fields or files

All numeric/unit grounding, DOI/citation, locked-span, causal-overclaim,
evidence_map, and status honesty checks emit structured `warnings[]` (exit 0).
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
from check_fact_preservation import audit_cross_section_consistency  # noqa: E402

VALID_STATUS = {"success", "partial", "unable_to_determine", "cannot_determine", "refused", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|EXAMPLE-NOT-A-TEST-CASE)\b|\[insert\b|<placeholder>", re.IGNORECASE)
CONSTRUCTION_PREFIX_RE = re.compile(r"^(?:以下是|为您生成的|修改后正文[:：]|```)", re.IGNORECASE)
STAT_CLAIM_NUM_RE = re.compile(
    r"(?:(?:P|p|n|N|OR|HR|RR|CI|r|R2|R²)\s*[=<>≤≥:]\s*(-?\d+(?:\.\d+)?)|"
    r"(-?\d+(?:\.\d+)?)\s*(?:%|‰|mg|g|kg|µg|ug|mL|L|mm|cm|nm|µm|°C|h|min|patients|cases|samples|例|名))",
    re.IGNORECASE,
)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
CITE_AY_RE = re.compile(r"\(([A-Z][A-Za-z\-']+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-']+)?,\s*\d{4}[a-z]?)\)")
CITE_TEX_RE = re.compile(r"\\cite[a-z]*\{([^}]+)\}")
CAUSAL_OVERCLAIM_RE = re.compile(
    r"(?:直接证明了[^。；\n]{0,20}因果|确证了[^。；\n]{0,20}导致|definitively\s+proves?\s+causation|"
    r"proves?\s+that\s+.{1,40}\s+directly\s+causes)",
    re.IGNORECASE,
)


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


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
    if not res_path.exists():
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

    missing_fields: list[str] = []
    missing_files: list[str] = []
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                fp = out_dir / str(spec["value"])
                if not fp.exists() or fp.stat().st_size == 0:
                    if spec.get("required", True):
                        missing_files.append(str(spec["value"]))
                    else:
                        warnings.append(f"Optional output_contract file missing: {spec['value']}")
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

    for mf in missing_fields:
        critical_errors.append(f"output_contract missing required field: {mf}")
    for mfile in missing_files:
        critical_errors.append(f"output_contract missing/empty file: {mfile}")

    status_obj = res.get("status")
    status_code = status_obj.get("code", "") if isinstance(status_obj, dict) else str(status_obj or "")

    deliv = res.get("deliverable")
    text = ""
    if isinstance(deliv, dict):
        text = str(deliv.get("text") or "").strip()
    elif isinstance(deliv, str):
        text = deliv.strip()
    elif isinstance(res.get("result"), dict):
        text = str(res["result"].get("text") or "").strip()

    if not text and status_code not in ("unable_to_determine", "cannot_determine", "refused", "failed"):
        critical_errors.append("Empty deliverable: result.json contains no manuscript text")

    if any(PLACEHOLDER_RE.search(s) for s in iter_strings(res)):
        critical_errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum)")

    # Advisory diagnostics (warnings only)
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
        allowed_raw_nums = set(fact_reg.get("raw_numbers") or [])
        allowed_dois = {d.lower() for d in (fact_reg.get("dois") or [])}
        for b in index_data.get("bib_entries") or []:
            if b.get("doi"):
                allowed_dois.add(str(b["doi"]).lower())

        if allowed_raw_nums:
            for m in STAT_CLAIM_NUM_RE.finditer(text):
                num_val = m.group(1) or m.group(2)
                if num_val and num_val not in allowed_raw_nums:
                    warnings.append(f"Ungrounded numeric/unit claim '{m.group(0).strip()}' absent from indexed materials")

        for doi in DOI_RE.findall(text):
            if doi.lower() not in allowed_dois:
                warnings.append(f"Unverified DOI '{doi}' absent from input materials")

        bib_keys = {str(b.get("key") or "") for b in (index_data.get("bib_entries") or []) if b.get("key")}
        if bib_keys:
            for m in CITE_TEX_RE.finditer(text):
                for k in m.group(1).split(","):
                    if k.strip() and k.strip() not in bib_keys:
                        warnings.append(f"Citation key '\\cite{{{k.strip()}}}' missing from bibliography materials")

        mat_corpus_norm = " ".join(b.get("text", "") for m in index_data.get("materials", []) for b in m.get("blocks", [])).lower()
        for m in CITE_AY_RE.finditer(text):
            inner = m.group(1)
            ay_m = re.match(r"([A-Za-z\-']+)[^0-9]*(\d{4})", inner)
            if ay_m and mat_corpus_norm:
                if ay_m.group(1).lower() not in mat_corpus_norm or ay_m.group(2) not in mat_corpus_norm:
                    warnings.append(f"Unverified author-year citation '({inner})' absent from input materials")

        norm_text = norm_ws(text)
        for idx, span in enumerate(index_data.get("locked_spans") or [], start=1):
            if norm_ws(span) not in norm_text:
                warnings.append(f"Locked span #{idx} was modified or dropped")

        if index_data.get("observational_design_detected") and CAUSAL_OVERCLAIM_RE.search(text):
            warnings.append("Causal overclaim detected despite observational/correlational study design")

        mat_ids = {m.get("material_id") for m in index_data.get("materials", [])}
        ev_map = res.get("evidence_map")
        if isinstance(ev_map, list):
            for i, item in enumerate(ev_map):
                if isinstance(item, dict) and mat_ids and item.get("material_id") not in mat_ids and item.get("material_id") not in ("case.json", "task.md"):
                    warnings.append(f"evidence_map[{i}] references unknown material_id {item.get('material_id')!r}")

        conflicts = index_data.get("conflicts_and_gaps", {}).get("conflicts", [])
        if conflicts and status_code == "success" and not res.get("uncertainties"):
            warnings.append("Material conflicts exist in input; status='success' with empty uncertainties is discouraged")

    cs_mismatches: list[dict[str, Any]] = []
    if text:
        cs_audit = audit_cross_section_consistency(text)
        cs_mismatches = cs_audit["cross_section_mismatches"]
        for mm in cs_mismatches:
            warnings.append(f"Cross-section numeric inconsistency: {mm['detail']}")

    return {
        "valid": len(critical_errors) == 0,
        "case_id": res.get("case_id"),
        "status_code": status_code,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
        "cross_section_mismatches": cs_mismatches,
        "contract_summary": {
            "case_id_expected": expected_cid,
            "case_id_actual": res.get("case_id"),
            "missing_contract_fields": missing_fields,
            "missing_contract_files": missing_files,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking V2 validator for challenge-308a6fdc result.json")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--index", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--report", default="")
    args = parser.parse_args()

    case_data: dict[str, Any] = {}
    if args.case_json and Path(args.case_json).exists():
        case_data = json.loads(Path(args.case_json).read_text(encoding="utf-8"))
    else:
        for cand in (Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input" / "case.json"):
            if cand.exists():
                case_data = json.loads(cand.read_text(encoding="utf-8"))
                break

    index_data: dict[str, Any] = {}
    if args.index and Path(args.index).exists():
        index_data = json.loads(Path(args.index).read_text(encoding="utf-8"))
    else:
        for cand in (Path("/app/work/material_index.json"), Path.cwd() / "work" / "material_index.json"):
            if cand.exists():
                index_data = json.loads(cand.read_text(encoding="utf-8"))
                break

    out_dir = Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else (Path.cwd() / "output"))
    rep = validate(case_data, index_data, out_dir)
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
